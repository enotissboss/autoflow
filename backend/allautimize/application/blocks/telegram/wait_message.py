"""Action ``telegram.wait_message``: pause the run until a message comes to the bot (Р7).

Telegram Bot API cannot read a message by id: messages come only as updates of the bot.
So «read the answer» is a wait: the run pauses, the Telegram listener gives it the first
fitting message, or the time runs out.
"""

import re
from datetime import datetime, timedelta
from typing import Any, ClassVar

from pydantic import Field, ValidationError, field_validator, model_validator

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
    TelegramMedia,
    TelegramMessage,
    TelegramPhoto,
    TelegramUser,
)
from allautimize.application.blocks.telegram.send_message import MAX_TEXT_LENGTH, thread_of

__all__ = [
    "WaitMessage",
    "WaitMessageSettings",
    "WaitMessageOutput",
    "RECEIVED_PORT",
    "numeric_id",
    "wait_minutes_field",
    "remind_times_field",
    "remind_minutes_field",
    "remind_text_field",
    "reminders",
    "check_remind_text",
    "MAX_REMINDERS",
]

#: str: Port of the waiting block when the event came.
RECEIVED_PORT = "received"
#: int: Most reminders of a wait («Если нет ответа — напомнить», TZ-controls, этап 6).
MAX_REMINDERS = 10
#: re.Pattern: Numeric id (groups are negative).
_NUMERIC = re.compile(r"^-?\d+$")
#: dict[str, str]: Type of the message content → title in the form.
_CONTENT_CHOICES = {
    "any": "Любое",
    "text": "Только текст",
    "photo": "Только фото",
    "video_note": "Только кружок",
    "video": "Только видео",
    "animation": "Только гифка",
    "voice": "Только голосовое",
    "document": "Только файл",
}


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


def remind_times_field() -> Any:
    """«Если нет ответа — напомнить, раз»: 0 — no reminders (as before)."""
    return Field(
        default=0,
        ge=0,
        le=MAX_REMINDERS,
        title="Если нет ответа — напомнить, раз",
        description="0 — не напоминать. Напоминания идут, пока не вышло «Ждать не дольше»",
    )


def remind_minutes_field() -> Any:
    """How often to remind, minutes."""
    return Field(default=10, ge=1, le=1440, title="Напоминать каждые, минут")


def remind_text_field(description: str) -> Any:
    """Text of a reminder."""
    return template_field(
        "Текст напоминания",
        default="",
        max_length=MAX_TEXT_LENGTH,
        examples=["Напоминаю: ждём ответ"],
        description=description,
    )


def reminders(times: int, minutes: int) -> dict[str, Any]:
    """Arguments of :class:`WaitFor` for reminders (none if ``times`` is 0)."""
    if times <= 0:
        return {}
    return {"remind_every": timedelta(minutes=minutes), "remind_times": times}


def check_remind_text(times: int, text: str) -> None:
    """A reminder of a wait for a message or a reaction needs its text.

    Raises:
        ValueError: Reminders are on, the text is empty.
    """
    if times > 0 and not text.strip():
        raise ValueError("Напишите текст напоминания или поставьте 0 напоминаний")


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
    # Optional, so the version stays 1: only in a topic or a thread (TZ-controls, этап 1).
    thread_id: str = template_field(
        "Только в топике или ветке (ID, пусто — везде)",
        default="",
        examples=["{{ n1.message.thread_id }}"],
    )

    # Optional, so the version stays 1 (TZ-controls, этап 6).
    remind_times: int = remind_times_field()
    remind_minutes: int = remind_minutes_field()
    remind_text: str = remind_text_field(
        "Уйдёт в этот чат (в топик и ответом на сообщение, если они заданы)"
    )

    @model_validator(mode="after")
    def _reminder(self) -> "WaitMessageSettings":
        check_remind_text(self.remind_times, self.remind_text)
        return self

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

    @field_validator("thread_id")
    @classmethod
    def _thread(cls, value: str) -> str:
        return numeric_id(value, "ID топика")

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
    # Optional, so the version stays 1 (TZ-controls, этап 1).
    thread_id: int = Field(default=0, title="Топик или ветка (0 — нет)")
    reply_to_message_id: int = Field(default=0, title="Ответ на сообщение (ID, 0 — не ответ)")
    # Optional, so the version stays 1 (TZ-aurora, этап 1).
    content: str = Field(
        default="", title="Что пришло", description="text, photo, video_note, video, …"
    )
    media: TelegramMedia = Field(
        default_factory=TelegramMedia, title="Кружок, видео, гифка или голосовое"
    )
    link: str = Field(default="", title="Ссылка на сообщение")


class WaitMessage(WaitBlock[WaitMessageSettings, WaitMessageOutput]):
    """Waits for a message in a chat: an answer to a question, a photo from a user."""

    type: ClassVar[str] = "telegram.wait_message"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "from_user_id",
            "reply_to_message_id",
            "thread_id",
            "remind_times",
            "remind_minutes",
            "remind_text",
        }
    )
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
    history_fields: ClassVar[frozenset[str]] = frozenset({"content", "date"})

    async def wait_for(self, settings: WaitMessageSettings, ctx: ExecutionContext) -> WaitFor:
        """Wait for updates of the bot; the bot must be of the owner."""
        await ctx.telegram(settings.credential_id)  # FatalError if not the owner's bot
        return WaitFor(
            TriggerKind.TELEGRAM_MESSAGE,
            settings.credential_id,
            timedelta(minutes=settings.timeout_minutes),
            **reminders(settings.remind_times, settings.remind_minutes),
        )

    async def remind(self, settings: WaitMessageSettings, ctx: ExecutionContext) -> None:
        """Remind in the chat (in the topic, as a reply to the message the answer is to)."""
        bot = await ctx.telegram(settings.credential_id)
        reply_to = int(settings.reply_to_message_id) if settings.reply_to_message_id else None
        thread = thread_of(settings.thread_id)
        extra = {"thread_id": thread} if thread is not None else {}
        await bot.send_message(int(settings.chat_id), settings.remind_text, reply_to, None, **extra)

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
        if not _content_fits(settings.content, raw, message):
            return None
        if settings.from_user_id.strip() and str(message.from_.id) != settings.from_user_id.strip():
            return None
        reply = raw.get("reply_to_message") or {}
        wanted_reply = settings.reply_to_message_id.strip()
        if wanted_reply and str(reply.get("message_id")) != wanted_reply:
            return None
        wanted_thread = settings.thread_id.strip()
        if wanted_thread and wanted_thread != "0" and str(message.thread_id) != wanted_thread:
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
                "thread_id": message.thread_id,
                "reply_to_message_id": message.reply_to.message_id,
                "content": message.content,
                "media": message.media,
                "link": message.link,
            }
        )
        return BlockResult(output, RECEIVED_PORT)

    def on_timeout(self, settings: WaitMessageSettings) -> BlockResult[WaitMessageOutput]:
        """No message in time."""
        return BlockResult(WaitMessageOutput(received=False), TIMEOUT_PORT)


def _content_fits(content: str, raw: dict[str, Any], message: TelegramMessage) -> bool:
    """«Тип сообщения»: text and photo — as before, the other kinds — by ``message.content``."""
    if content == "any":
        return True
    if content == "text":
        return bool(raw.get("text"))
    if content == "photo":
        return bool(raw.get("photo"))
    return message.content == content
