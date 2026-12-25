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

__all__ = ["SendMessage", "SendMessageSettings", "SendMessageOutput", "split_text", "MAX_LONG_TEXT"]

#: re.Pattern: numeric chat id (groups are negative).
_NUMERIC_CHAT = re.compile(r"^-?\d+$")
#: int: Telegram limit of a message text.
MAX_TEXT_LENGTH = 4096
#: int: Longest text of «Отправить сообщение»: a longer one than :data:`MAX_TEXT_LENGTH` goes as
#: several messages (TZ-controls, этап 6), up to about ten.
MAX_LONG_TEXT = 40_000


class SendMessageSettings(TelegramBotSettings):
    """Settings of ``telegram.send_message``."""

    to: str = to_field()
    chat_id: str = chat_field("ID чата", ["{{ n1.message.chat.id }}"])
    person: str = person_field()
    # Up to MAX_LONG_TEXT after the templates: a long report goes as several messages.
    text: str = template_field(
        "Текст сообщения",
        min_length=1,
        max_length=MAX_LONG_TEXT,
        description="Длиннее 4096 символов — уйдёт несколькими сообщениями, по строкам",
    )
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
    # Optional, so the version stays 1: a topic of a supergroup (TZ-controls, этап 1).
    thread_id: str = template_field(
        "Топик (ID, пусто — общий чат)",
        default="",
        examples=["{{ n1.message.thread_id }}"],
        description="Топик супергруппы или ветка комментариев к посту канала",
    )


class SendMessageOutput(BlockOutput):
    """Output of ``telegram.send_message``."""

    message_id: int = Field(
        title="ID отправленного сообщения", description="Длинный текст — последнего (с кнопками)"
    )
    message_ids: list[int] = Field(
        default_factory=list, title="ID всех частей", description="Если текст ушёл частями"
    )


class SendMessage(TelegramActionBlock[SendMessageSettings, SendMessageOutput]):
    """Sends a plain text message on behalf of the bot."""

    type: ClassVar[str] = "telegram.send_message"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "reply_to_trigger",
            "buttons",
            "reply_to_message_id",
            "thread_id",
        }
    )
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
        thread = thread_of(settings.thread_id)
        # Without a topic the call stays as before (the doubles of the client in tests too).
        extra = {"thread_id": thread} if thread is not None else {}
        parts = split_text(settings.text)
        ids: list[int] = []
        for number, part in enumerate(parts, start=1):
            # The first part answers the message, the buttons are under the last one.
            ids.append(
                await bot.send_message(
                    chat_id,
                    part,
                    reply_to if number == 1 else None,
                    (buttons or None) if number == len(parts) else None,
                    **extra,
                )
            )
        return BlockResult(SendMessageOutput(message_id=ids[-1], message_ids=ids))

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


def split_text(text: str, limit: int = MAX_TEXT_LENGTH) -> list[str]:
    """Parts of a text for Telegram: by lines, a too long line by words, a too long word by
    characters. The length is in UTF-16 units, as Telegram counts it (an emoji is two).
    """
    if _units(text) <= limit:
        return [text]
    parts: list[str] = []
    current = ""
    for line in text.split("\n"):
        for piece in _cut(line, limit):
            candidate = f"{current}\n{piece}" if current else piece
            if _units(candidate) <= limit:
                current = candidate
            else:
                parts.append(current)
                current = piece
    parts.append(current)
    return [part.rstrip() for part in parts if part.strip()]


def _units(text: str) -> int:
    """Length in UTF-16 units."""
    return len(text) + sum(1 for ch in text if ord(ch) > 0xFFFF)


def _cut(line: str, limit: int) -> list[str]:
    """A line in pieces of at most ``limit``: by words, a too long word by characters."""
    if _units(line) <= limit:
        return [line]
    pieces: list[str] = []
    current = ""
    for word in re.findall(r"\S+\s*|\s+", line):
        while _units(word) > limit:
            head = _head(word, limit)
            if current:
                pieces.append(current)
                current = ""
            pieces.append(head)
            word = word[len(head) :]
        if _units(current + word) <= limit:
            current += word
        else:
            pieces.append(current)
            current = word
    if current:
        pieces.append(current)
    return pieces


def _head(text: str, limit: int) -> str:
    """The longest start of a text of at most ``limit`` UTF-16 units."""
    units = 0
    for index, ch in enumerate(text):
        units += 2 if ord(ch) > 0xFFFF else 1
        if units > limit:
            return text[:index]
    return text


def thread_of(value: str) -> int | None:
    """Topic to send to; empty or 0 — the chat itself.

    Raises:
        FatalError: Not a topic id.
    """
    value = value.strip()
    if not value or value == "0":
        return None
    if not value.isdigit():
        raise FatalError(f"«Топик»: «{value[:40]}» — не ID топика")
    return int(value)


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
