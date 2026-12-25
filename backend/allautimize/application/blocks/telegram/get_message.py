"""Action ``telegram.get_message`` («Сообщение по ID»): a message of a chat and the chain above it.

Only a Telegram account reads a message by id (a bot sees only new messages). An account in a
trigger knows only the id of the message it answers; this block gives its text, author, photo,
and — if asked — the whole chain up to the first message (TZ-aurora, этап 3).
"""

from datetime import UTC, datetime
from typing import ClassVar
from uuid import UUID

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    Port,
    TelegramClient,
    credential_field,
    template_field,
)
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_USER_CREDENTIAL,
    TelegramActionBlock,
    TelegramBotSettings,
    chat_ref,
)
from allautimize.application.blocks.telegram.message_received import TelegramChat, TelegramMessage

__all__ = ["GetMessage", "GetMessageSettings", "GetMessageOutput", "MAX_CHAIN"]

#: int: Most messages above the message in a chain.
MAX_CHAIN = 20
#: str: Port when the message is found.
FOUND_PORT = "found"
#: str: Port when there is no such message.
NOT_FOUND_PORT = "not_found"


def _empty() -> TelegramMessage:
    """An empty message: the fields are known to the form hints, the values are empty."""
    return TelegramMessage(
        message_id=0, date=datetime.fromtimestamp(0, UTC), chat=TelegramChat(id=0)
    )


class GetMessageSettings(TelegramBotSettings):
    """Settings of ``telegram.get_message``."""

    credential_id: UUID = credential_field("Аккаунт Telegram")
    chat: str = template_field(
        "Чат",
        min_length=1,
        examples=["{{ n1.message.chat.id }}", "-1001234567890", "Время сделки 2.0"],
        description="ID, @username или точное название чата, где состоит аккаунт",
    )
    message_id: str = template_field(
        "ID сообщения",
        min_length=1,
        examples=["{{ n1.message.reply_to.message_id }}"],
    )
    chain: bool = Field(
        default=False,
        title="Подняться по ответам до первого сообщения",
        description=f"Не больше {MAX_CHAIN} сообщений вверх",
    )

    @field_validator("message_id")
    @classmethod
    def _numeric(cls, value: str) -> str:
        text = value.strip()
        if not text.isdigit() or int(text) <= 0:
            raise ValueError("Нужен номер сообщения, например 123")
        return text


class GetMessageOutput(BlockOutput):
    """Output of ``telegram.get_message``; when there is no message the fields are empty."""

    found: bool = Field(title="Сообщение найдено")
    message: TelegramMessage = Field(default_factory=_empty, title="Сообщение")
    chain: list[TelegramMessage] = Field(
        default_factory=list,
        title="Цепочка вверх",
        description="На что ответили, на что ответили там… — до первого сообщения",
    )
    root: TelegramMessage = Field(
        default_factory=_empty,
        title="Первое сообщение цепочки",
        description="С него началась ветка; без цепочки — само сообщение",
    )


class GetMessage(TelegramActionBlock[GetMessageSettings, GetMessageOutput]):
    """Reads a message by its id and, if asked, the messages it answers (an account only)."""

    type: ClassVar[str] = "telegram.get_message"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Сообщение по ID"
    description: ClassVar[str] = (
        "Достаёт сообщение по номеру: текст, автора, фото — и, если нужно, всю цепочку ответов "
        "до первого сообщения. Только аккаунт Telegram."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_USER_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Найдено"),
        Port(NOT_FOUND_PORT, "Не найдено"),
    )
    timeout: ClassVar[float] = 120.0
    Settings = GetMessageSettings
    Output = GetMessageOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"found", "message.content"})

    async def call(
        self, bot: TelegramClient, settings: GetMessageSettings, ctx: ExecutionContext
    ) -> BlockResult[GetMessageOutput]:
        """Read the message and its chain.

        Raises:
            FatalError: Not an account, or no such chat.
            RetryableError: Telegram is unavailable.
        """
        chat = chat_ref(settings.chat)
        depth = MAX_CHAIN if settings.chain else 0
        raw = await bot.message_chain(chat, int(settings.message_id), depth)
        if not raw:
            return BlockResult(GetMessageOutput(found=False), NOT_FOUND_PORT)
        messages = [TelegramMessage.model_validate(m) for m in raw]
        output = GetMessageOutput(
            found=True, message=messages[0], chain=messages[1:], root=messages[-1]
        )
        return BlockResult(output, FOUND_PORT)
