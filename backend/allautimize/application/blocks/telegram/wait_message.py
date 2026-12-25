"""Action ``telegram.wait_message``: pause the run until a message comes to the bot (Р7).

Telegram Bot API cannot read a message by id: messages come only as updates of the bot.
So «read the answer» is a wait: the run pauses, the Telegram listener gives it the first
fitting message, or the time runs out.
"""

import re
from datetime import datetime, timedelta
from typing import ClassVar

from pydantic import Field, ValidationError, field_validator

from allautimize.application.blocks.base import (
    MAX_WAIT,
    TIMEOUT_PORT,
    BlockOutput,
    BlockResult,
    ExecutionContext,
    Port,
    TriggerEvent,
    TriggerKind,
    WaitBlock,
    WaitFor,
    choice_field,
    template_field,
)
from allautimize.application.blocks.telegram.base import TELEGRAM_CREDENTIAL, TelegramBotSettings
from allautimize.application.blocks.telegram.message_received import (
    TelegramMessage,
    TelegramPhoto,
    TelegramUser,
)

__all__ = [
    "WaitMessage",
    "WaitMessageSettings",
    "WaitMessageOutput",
    "RECEIVED_PORT",
    "numeric_id",
    "wait_minutes_field",
]

#: str: Port of the waiting block when the event came.
RECEIVED_PORT = "received"
#: re.Pattern: Numeric id (groups are negative).
_NUMERIC = re.compile(r"^-?\d+$")
#: dict[str, str]: Type of the message content → title in the form.
_CONTENT_CHOICES = {"any": "Любое", "text": "Только текст", "photo": "Только фото"}


def numeric_id(value: str, what: str) -> str:
    """Check a numeric id typed or substituted by a template (empty — not set).

    Raises:
        ValueError: The value is not a number.
    """
    value = value.strip()
    if value and not _NUMERIC.match(value) and "{{" not in value:
        raise ValueError(f"{what}: ожидается число")
    return value


def wait_minutes_field() -> int:
    """Field «how long to wait», minutes, up to :data:`MAX_WAIT` (Р8)."""
    return Field(  # type: ignore[no-any-return]
        default=60,
        ge=1,
        le=int(MAX_WAIT.total_seconds() // 60),
        title="Ждать не дольше, минут (до 7 суток — 10080)",
    )


class WaitMessageSettings(TelegramBotSettings):
    """Settings of ``telegram.wait_message``."""

    chat_id: str = template_field(
        "ID чата",
        min_length=1,
        examples=["{{ n1.message.chat.id }}"],
        description="Число (группы — с минусом)",
    )
    content: str = choice_field("Тип сообщения", _CONTENT_CHOICES, "any")
    from_user_id: str = template_field(
        "От кого (ID пользователя, пусто — от любого)",
        default="",
        examples=["{{ n1.message.from.id }}"],
    )
    reply_to_message_id: str = template_field(
        "Только ответ на сообщение (ID, пусто — любое)",
        default="",
        examples=["{{ n2.message_id }}"],
    )
    timeout_minutes: int = wait_minutes_field()

    @field_validator("chat_id")
    @classmethod
    def _chat(cls, value: str) -> str:
        return numeric_id(value, "ID чата")

    @field_validator("from_user_id")
    @classmethod
    def _user(cls, value: str) -> str:
        return numeric_id(value, "ID пользователя")

    @field_validator("reply_to_message_id")
    @classmethod
    def _reply(cls, value: str) -> str:
        return numeric_id(value, "ID сообщения")

    @field_validator("content")
    @classmethod
    def _known_content(cls, value: str) -> str:
        if value not in _CONTENT_CHOICES:
            raise ValueError("Выберите тип сообщения из списка")
        return value


class WaitMessageOutput(BlockOutput):
    """Output of ``telegram.wait_message``; when the time is out the fields are empty."""

    received: bool = Field(title="Сообщение получено")
    text: str = Field(default="", title="Текст или подпись к фото")
    message_id: int = Field(default=0, title="ID сообщения")
    chat_id: int = Field(default=0, title="ID чата")
    from_: TelegramUser = Field(default_factory=lambda: TelegramUser(id=0), alias="from")
    date: datetime | None = Field(default=None, title="Когда отправлено")
    has_photo: bool = Field(default=False, title="В сообщении есть фото")
    photo: TelegramPhoto = Field(default_factory=TelegramPhoto, title="Фото")


class WaitMessage(WaitBlock[WaitMessageSettings, WaitMessageOutput]):
    """Waits for a message in a chat: an answer to a question, a photo from a user."""

    type: ClassVar[str] = "telegram.wait_message"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Ждать сообщение"
    description: ClassVar[str] = (
        "Приостанавливает схему, пока в чат не придёт подходящее сообщение (до 7 суток). "
        "Выходы: «Получено» и «Время вышло»."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(RECEIVED_PORT, "Получено"),
        Port(TIMEOUT_PORT, "Время вышло"),
    )
    Settings = WaitMessageSettings
    Output = WaitMessageOutput

    async def wait_for(self, settings: WaitMessageSettings, ctx: ExecutionContext) -> WaitFor:
        """Wait for updates of the bot; the bot must be of the owner."""
        await ctx.telegram(settings.credential_id)  # FatalError if not the owner's bot
        return WaitFor(
            TriggerKind.TELEGRAM_MESSAGE,
            settings.credential_id,
            timedelta(minutes=settings.timeout_minutes),
        )

    def on_event(
        self, settings: WaitMessageSettings, event: TriggerEvent
    ) -> BlockResult[WaitMessageOutput] | None:
        """A message of the chat that fits the content, the author and the reply filters."""
        if event.kind != TriggerKind.TELEGRAM_MESSAGE:
            return None
        raw = dict(event.payload)
        text = str(raw.get("text") or raw.get("caption") or "")
        sizes = raw.get("photo") or []
        try:
            message = TelegramMessage.model_validate({**raw, "text": text})
            photo = (
                TelegramPhoto.model_validate(max(sizes, key=lambda p: p["width"] * p["height"]))
                if sizes
                else TelegramPhoto()
            )
        except (ValidationError, KeyError, TypeError):
            return None  # not a chat message
        if str(message.chat.id) != settings.chat_id.strip():
            return None
        if settings.content == "text" and not raw.get("text"):
            return None
        if settings.content == "photo" and not sizes:
            return None
        if settings.from_user_id.strip() and str(message.from_.id) != settings.from_user_id.strip():
            return None
        reply = raw.get("reply_to_message") or {}
        wanted_reply = settings.reply_to_message_id.strip()
        if wanted_reply and str(reply.get("message_id")) != wanted_reply:
            return None
        output = WaitMessageOutput.model_validate(
            {
                "received": True,
                "text": text,
                "message_id": message.message_id,
                "chat_id": message.chat.id,
                "from": message.from_,
                "date": message.date,
                "has_photo": bool(sizes),
                "photo": photo,
            }
        )
        return BlockResult(output, RECEIVED_PORT)

    def on_timeout(self, settings: WaitMessageSettings) -> BlockResult[WaitMessageOutput]:
        """No message in time."""
        return BlockResult(WaitMessageOutput(received=False), TIMEOUT_PORT)
