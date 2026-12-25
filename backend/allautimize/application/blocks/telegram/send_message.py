"""Action ``telegram.send_message``: send a message from a bot of the user."""

import re
from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    TelegramClient,
    template_field,
)
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_BOT_CREDENTIAL,
    TelegramActionBlock,
    TelegramBotSettings,
    chat_field,
    person_field,
    target_chat,
    to_field,
)

__all__ = ["SendMessage", "SendMessageSettings", "SendMessageOutput"]

#: re.Pattern: numeric chat id (groups are negative).
_NUMERIC_CHAT = re.compile(r"^-?\d+$")
#: int: Telegram limit of a message text.
MAX_TEXT_LENGTH = 4096


class SendMessageSettings(TelegramBotSettings):
    """Settings of ``telegram.send_message``."""

    to: str = to_field()
    chat_id: str = chat_field("ID чата", ["{{ n1.message.chat.id }}"])
    person: str = person_field()
    text: str = template_field("Текст сообщения", min_length=1, max_length=MAX_TEXT_LENGTH)
    reply_to_trigger: bool = Field(default=False, title="Ответить на исходное сообщение")
    # Optional, so the version stays 1; wins over reply_to_trigger (ТЗ «блоки редактора», этап Б).
    # Optional, version stays 1: buttons start «Нажата кнопка» (ТЗ «блоки», этап Д).
    buttons: list[str] = Field(
        default_factory=list, max_length=8, title="Кнопки под сообщением (необязательно)"
    )
    reply_to_message_id: str = template_field(
        "Ответить на",
        default="",
        examples=["{{ n1.message.message_id }}"],
        description="Сообщение, на которое ответить; пусто — просто отправить",
    )


class SendMessageOutput(BlockOutput):
    """Output of ``telegram.send_message``."""

    message_id: int = Field(title="ID отправленного сообщения")


class SendMessage(TelegramActionBlock[SendMessageSettings, SendMessageOutput]):
    """Sends a plain text message on behalf of the bot."""

    type: ClassVar[str] = "telegram.send_message"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Отправить сообщение в Telegram"
    description: ClassVar[str] = (
        "Отправляет сообщение от имени бота или аккаунта. Кнопки под сообщением — только у бота."
    )
    Settings = SendMessageSettings
    Output = SendMessageOutput

    def credential_type_for(self, field: str, settings: dict[str, Any]) -> str | None:
        """Buttons under a message are sent only by a bot: an account cannot (Telegram)."""
        buttons = settings.get("buttons")
        if isinstance(buttons, list) and any(str(text).strip() for text in buttons):
            return TELEGRAM_BOT_CREDENTIAL
        return super().credential_type_for(field, settings)

    async def call(
        self, bot: TelegramClient, settings: SendMessageSettings, ctx: ExecutionContext
    ) -> BlockResult[SendMessageOutput]:
        """Send the message.

        Raises:
            FatalError: The trigger has no message to reply to; Telegram rejected the request.
            RetryableError: Telegram is unavailable.
        """
        chat_id = await target_chat(bot, settings.to, settings.chat_id, settings.person, ctx)
        reply_to = _message_id(settings.reply_to_message_id)
        if reply_to is None and settings.reply_to_trigger and settings.to == "chat":
            reply_to = self._trigger_message_id(ctx)
        buttons = [
            (text.strip()[:60], f"b:{i}") for i, text in enumerate(settings.buttons) if text.strip()
        ]
        message_id = await bot.send_message(chat_id, settings.text, reply_to, buttons or None)
        return BlockResult(SendMessageOutput(message_id=message_id))

    @staticmethod
    def _trigger_message_id(ctx: ExecutionContext) -> int:
        """Id of the message that started the run.

        Raises:
            FatalError: The run was not started by a Telegram message.
        """
        message: Any = ctx.trigger_payload.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("message_id"), int):
            raise FatalError(
                "Ответить можно только на сообщение, которое запустило автоматизацию "
                "(триггер «Сообщение в Telegram»)."
            )
        return int(message["message_id"])


def _message_id(value: str) -> int | None:
    """Id of the message to reply to; empty — none.

    Raises:
        FatalError: Not a message id.
    """
    value = value.strip()
    if not value:
        return None
    if not value.isdigit():
        raise FatalError(f"«Ответить на»: «{value[:40]}» — не ID сообщения")
    return int(value)
