"""Action ``telegram.wait_reaction``: pause the run until a reaction to a message (Р7).

Bot API has no «reactions of a message» method: reactions come only as ``message_reaction``
updates, and only to a bot that is an administrator of the group.
"""

from datetime import timedelta
from typing import Any, ClassVar

from pydantic import Field, ValidationError, field_validator, model_validator

from allautimize.application.blocks.base import (
    TIMEOUT_PORT,
    BlockOutput,
    BlockResult,
    ExecutionContext,
    Port,
    TriggerEvent,
    TriggerKind,
    WaitBlock,
    WaitFor,
    template_field,
)
from allautimize.application.blocks.telegram.base import TELEGRAM_CREDENTIAL, TelegramBotSettings
from allautimize.application.blocks.telegram.message_received import TelegramUser
from allautimize.application.blocks.telegram.wait_message import (
    check_remind_text,
    numeric_id,
    remind_minutes_field,
    remind_text_field,
    remind_times_field,
    reminders,
    wait_minutes_field,
)

__all__ = ["WaitReaction", "WaitReactionSettings", "WaitReactionOutput", "REACTION_PORT"]

#: str: Port when a fitting reaction came.
REACTION_PORT = "reaction"


class WaitReactionSettings(TelegramBotSettings):
    """Settings of ``telegram.wait_reaction``."""

    chat_id: str = template_field(
        "ID чата",
        min_length=1,
        examples=["{{ n1.message.chat.id }}"],
        description="Число (группы — с минусом). Бот должен быть администратором группы",
    )
    message_id: str = template_field(
        "ID сообщения",
        min_length=1,
        examples=["{{ n2.message_id }}"],
        description="Обычно — ID из блока «Отправить сообщение»",
    )
    emojis: list[str] = Field(
        default_factory=list,
        title="Какие реакции считать (пусто — любые)",
        examples=[["👍", "👎"]],
    )
    timeout_minutes: int = wait_minutes_field()
    # Optional, so the version stays 1 (TZ-controls, этап 6).
    remind_times: int = remind_times_field()
    remind_minutes: int = remind_minutes_field()
    remind_text: str = remind_text_field("Уйдёт ответом на сообщение, реакцию на которое ждём")

    @model_validator(mode="after")
    def _reminder(self) -> "WaitReactionSettings":
        check_remind_text(self.remind_times, self.remind_text)
        return self

    @field_validator("chat_id")
    @classmethod
    def _chat(cls, value: str) -> str:
        return numeric_id(value, "ID чата")

    @field_validator("message_id")
    @classmethod
    def _message(cls, value: str) -> str:
        return numeric_id(value, "ID сообщения")

    @field_validator("emojis")
    @classmethod
    def _strip(cls, value: list[str]) -> list[str]:
        return [emoji.strip() for emoji in value if emoji.strip()]


class WaitReactionOutput(BlockOutput):
    """Output of ``telegram.wait_reaction``; when the time is out the fields are empty."""

    received: bool = Field(title="Реакция получена")
    emoji: str = Field(default="", title="Эмодзи реакции")
    # Not optional, so the form hints see its fields; an anonymous admin has id 0.
    user: TelegramUser = Field(default_factory=lambda: TelegramUser(id=0), title="Кто поставил")
    message_id: int = Field(default=0, title="ID сообщения")
    chat_id: int = Field(default=0, title="ID чата")


class WaitReaction(WaitBlock[WaitReactionSettings, WaitReactionOutput]):
    """Waits for a reaction to a message: 👍 / 👎 as an answer, an approval."""

    type: ClassVar[str] = "telegram.wait_reaction"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "remind_times",
            "remind_minutes",
            "remind_text",
        }
    )
    title: ClassVar[str] = "Ждать реакцию"
    description: ClassVar[str] = (
        "Приостанавливает схему, пока на сообщение не поставят реакцию (до 7 суток). "
        "Бот должен быть администратором группы, аккаунту достаточно состоять в ней. "
        "Выходы: «Реакция» и «Время вышло»."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(REACTION_PORT, "Реакция"),
        Port(TIMEOUT_PORT, "Время вышло"),
    )
    Settings = WaitReactionSettings
    Output = WaitReactionOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"emoji"})

    async def wait_for(self, settings: WaitReactionSettings, ctx: ExecutionContext) -> WaitFor:
        """Wait for reactions coming to the bot or the account; it must be of the owner."""
        await ctx.telegram(settings.credential_id)  # FatalError if not the owner's bot
        return WaitFor(
            TriggerKind.TELEGRAM_REACTION,
            settings.credential_id,
            timedelta(minutes=settings.timeout_minutes),
            **reminders(settings.remind_times, settings.remind_minutes),
        )

    async def remind(self, settings: WaitReactionSettings, ctx: ExecutionContext) -> None:
        """Remind with a reply to the message whose reaction is waited for."""
        bot = await ctx.telegram(settings.credential_id)
        await bot.send_message(
            int(settings.chat_id), settings.remind_text, int(settings.message_id)
        )

    def on_event(
        self, settings: WaitReactionSettings, event: TriggerEvent
    ) -> BlockResult[WaitReactionOutput] | None:
        """A new reaction to the message, one of the chosen emojis (or any).

        ``event.payload`` is a Bot API ``MessageReactionUpdated`` (JSON). Removing a reaction
        (an empty ``new_reaction``) does not count.
        """
        if event.kind != TriggerKind.TELEGRAM_REACTION:
            return None
        raw = event.payload
        chat: Any = raw.get("chat") or {}
        if str(chat.get("id")) != settings.chat_id.strip():
            return None
        if str(raw.get("message_id")) != settings.message_id.strip():
            return None
        emojis = [
            str(r.get("emoji"))
            for r in raw.get("new_reaction") or []
            if isinstance(r, dict) and r.get("type") == "emoji" and r.get("emoji")
        ]
        fitting = [e for e in emojis if not settings.emojis or e in settings.emojis]
        if not fitting:
            return None
        try:
            user = TelegramUser.model_validate(raw.get("user") or {"id": 0})
        except ValidationError:
            user = TelegramUser(id=0)
        output = WaitReactionOutput(
            received=True,
            emoji=fitting[0],
            user=user,
            message_id=int(raw["message_id"]),
            chat_id=int(chat["id"]),
        )
        return BlockResult(output, REACTION_PORT)

    def on_timeout(self, settings: WaitReactionSettings) -> BlockResult[WaitReactionOutput]:
        """No reaction in time."""
        return BlockResult(WaitReactionOutput(received=False), TIMEOUT_PORT)
