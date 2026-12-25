"""Trigger ``telegram.reaction_received`` («Реакция»): a reaction on a message in a chat.

A bot must be an administrator of the group: otherwise Telegram does not send reactions. An
account (TZ-aurora, этап 5) sees the recent reactions of the group messages it gets.
"""

from typing import Any, ClassVar

from pydantic import Field, ValidationError, field_validator

from allautimize.application.blocks.base import BlockOutput, TriggerBlock, TriggerEvent, TriggerKind
from allautimize.application.blocks.telegram.base import TELEGRAM_CREDENTIAL, TelegramBotSettings
from allautimize.application.blocks.telegram.message_received import TelegramUser

__all__ = ["ReactionReceived", "ReactionReceivedSettings", "ReactionReceivedOutput"]


class ReactionReceivedSettings(TelegramBotSettings):
    """Settings of ``telegram.reaction_received``."""

    chat_ids: list[int] = Field(default_factory=list, title="Чаты (пусто — все)")
    exclude_chat_ids: list[int] = Field(default_factory=list, title="Кроме чатов")
    emojis: list[str] = Field(
        default_factory=list,
        max_length=20,
        title="Какие реакции (пусто — любые)",
        examples=[["👍", "✅"]],
    )

    @field_validator("emojis")
    @classmethod
    def _strip(cls, value: list[str]) -> list[str]:
        return [emoji.strip() for emoji in value if emoji.strip()]


class ReactionReceivedOutput(BlockOutput):
    """Output of ``telegram.reaction_received``."""

    emoji: str = Field(title="Эмодзи реакции")
    user: TelegramUser = Field(default_factory=lambda: TelegramUser(id=0), title="Кто поставил")
    message_id: int = Field(title="ID сообщения")
    chat_id: int = Field(title="ID чата")


class ReactionReceived(TriggerBlock[ReactionReceivedSettings, ReactionReceivedOutput]):
    """Starts the automation when a reaction is put on any message in the chosen chats."""

    type: ClassVar[str] = "telegram.reaction_received"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Реакция в Telegram"
    description: ClassVar[str] = (
        "Запускает автоматизацию, когда на сообщение в чате поставили реакцию. "
        "Бот должен быть администратором группы; аккаунту достаточно состоять в ней."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_CREDENTIAL
    trigger_kind: ClassVar[TriggerKind] = TriggerKind.TELEGRAM_REACTION
    Settings = ReactionReceivedSettings
    Output = ReactionReceivedOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"emoji"})

    def matches(
        self, settings: ReactionReceivedSettings, event: TriggerEvent
    ) -> ReactionReceivedOutput | None:
        """A new reaction (not a removal) of the chosen emojis in the chosen chats.

        ``event.payload`` is a Bot API ``MessageReactionUpdated`` (JSON).
        """
        if event.kind != TriggerKind.TELEGRAM_REACTION:
            return None
        raw = event.payload
        chat: Any = raw.get("chat") or {}
        chat_id = chat.get("id")
        if not isinstance(chat_id, int) or not isinstance(raw.get("message_id"), int):
            return None
        if settings.chat_ids and chat_id not in settings.chat_ids:
            return None
        if chat_id in settings.exclude_chat_ids:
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
        return ReactionReceivedOutput(
            emoji=fitting[0], user=user, message_id=int(raw["message_id"]), chat_id=chat_id
        )
