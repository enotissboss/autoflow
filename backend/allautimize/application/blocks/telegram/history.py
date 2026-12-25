"""Action ``telegram.read_history`` («Сообщения чата за период»): messages of a chat for a period.

Only a Telegram account reads history (a bot sees only new messages). The chat is its id,
``@username`` or exact title. Messages come newest first, like the history in Telegram.

v1 — the last N hours. v2 — the last N hours, «since the last check» or from a date to a date;
only a topic, the replies to a message (the whole branch), some authors, a kind of content
(TZ-aurora, этап 2).
"""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, ClassVar
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BeforeValidator, Field, field_validator, model_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    TelegramClient,
    choice_field,
    credential_field,
    template_field,
)
from allautimize.application.blocks.data.dates import parse_datetime
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_USER_CREDENTIAL,
    TelegramActionBlock,
    TelegramBotSettings,
    chat_ref,
)
from allautimize.application.blocks.telegram.message_received import TelegramMessage, TelegramUser
from allautimize.application.blocks.values import list_template_field

__all__ = [
    "ReadHistory",
    "ReadHistorySettings",
    "ReadHistoryOutput",
    "ReadHistoryV2",
    "ReadHistoryV2Settings",
    "ReadHistoryV2Output",
]

#: int: Most messages read at once.
MAX_MESSAGES = 2000


class ReadHistorySettings(TelegramBotSettings):
    """Settings of ``telegram.read_history``."""

    credential_id: UUID = credential_field("Аккаунт Telegram")
    chat: str = template_field(
        "Чат",
        min_length=1,
        examples=["Время сделки 2.0", "-1001234567890", "@channel"],
        description="ID, @username или точное название чата, где состоит аккаунт",
    )
    hours: int = Field(default=48, ge=1, le=24 * 31, title="За сколько часов")
    limit: int = Field(default=500, ge=1, le=MAX_MESSAGES, title="Не больше сообщений")
    only_text: bool = Field(default=True, title="Только с текстом (без пустых фото и стикеров)")


class ReadHistoryOutput(BlockOutput):
    """Output of ``telegram.read_history``."""

    messages: list[TelegramMessage] = Field(
        default_factory=list, title="Сообщения (сначала новые)", description="{{ nX.messages }}"
    )
    count: int = Field(default=0, title="Сколько сообщений")
    since: datetime = Field(title="С какого момента (UTC)")


class ReadHistory(TelegramActionBlock[ReadHistorySettings, ReadHistoryOutput]):
    """Reads the messages of a chat for the last hours (an account only)."""

    type: ClassVar[str] = "telegram.read_history"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"limit", "only_text"})
    title: ClassVar[str] = "Сообщения чата за период"
    description: ClassVar[str] = (
        "Читает сообщения чата за последние часы — например, чтобы проверить, пришли ли "
        "отчёты. Только аккаунт Telegram: бот историю не видит."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_USER_CREDENTIAL
    timeout: ClassVar[float] = 120.0
    Settings = ReadHistorySettings
    Output = ReadHistoryOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"since"})

    async def call(
        self, bot: TelegramClient, settings: ReadHistorySettings, ctx: ExecutionContext
    ) -> BlockResult[ReadHistoryOutput]:
        """Read the history.

        Raises:
            FatalError: Not an account, or no such chat.
            RetryableError: Telegram is unavailable.
        """
        chat = chat_ref(settings.chat)
        since = datetime.now(UTC) - timedelta(hours=settings.hours)
        raw = await bot.history(chat, since, settings.limit)
        messages = [
            TelegramMessage.model_validate(m)
            for m in raw
            if not settings.only_text or str(m.get("text") or "").strip()
        ]
        return BlockResult(ReadHistoryOutput(messages=messages, count=len(messages), since=since))


#: dict[str, str]: Period of v2 → title in the form.
_PERIODS = {
    "hours": "За последние часы",
    "since_last": "С прошлой проверки",
    "range": "С даты по дату",
}
#: dict[str, str]: Content of v2 → title in the form (``TelegramMessage.content``).
_CONTENTS = {
    "any": "Любые",
    "text": "Только текст",
    "photo": "Только фото",
    "video_note": "Только кружки",
    "video": "Только видео",
    "animation": "Только гифки",
    "voice": "Только голосовые",
    "document": "Только файлы",
}
#: int: Longest period, hours (as v1).
MAX_HOURS = 24 * 31
#: re.Pattern: Separators of a list of authors typed by hand.
_SEPARATORS = re.compile(r"[\s,;]+")


def _names(value: Any) -> list[str]:
    """Authors: a list of a template or a text «@anya, 42»; ``@`` and case do not matter."""
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            value = json.loads(value)
        except ValueError:
            pass
    items = value if isinstance(value, list) else _SEPARATORS.split(str(value or ""))
    names = (str(item).strip().removeprefix("@").casefold() for item in items)
    return [name for name in names if name]


class ReadHistoryV2Settings(TelegramBotSettings):
    """Settings of ``telegram.read_history`` v2."""

    credential_id: UUID = credential_field("Аккаунт Telegram")
    chat: str = template_field(
        "Чат",
        min_length=1,
        examples=["Время сделки 2.0", "-1001234567890", "@channel"],
        description="ID, @username или точное название чата, где состоит аккаунт",
    )
    period: str = choice_field("За какой период", _PERIODS, "hours")
    hours: int = Field(
        default=24,
        ge=1,
        le=MAX_HOURS,
        title="За сколько часов",
        description="«С прошлой проверки» в первый раз берёт столько часов",
    )
    date_from: str = Field(
        default="",
        title="С (дата и время)",
        examples=["23.10.2026 09:00", "{{ n2.date }}"],
        json_schema_extra={"x-template": True, "x-show-if": {"period": "range"}},
    )
    date_to: str = Field(
        default="",
        title="По (пусто — сейчас)",
        examples=["23.10.2026 21:00"],
        json_schema_extra={"x-template": True, "x-show-if": {"period": "range"}},
    )
    timezone: str = Field(default="Europe/Moscow", title="Часовой пояс дат")
    replies_to: str = template_field(
        "Только ответы на сообщение (ID — вся ветка, пусто — все)",
        default="",
        examples=["{{ n1.message.message_id }}"],
    )
    authors: Annotated[list[str], BeforeValidator(_names)] = list_template_field(
        "Только от (@username или ID через запятую, пусто — от всех)",
        default_factory=list,
        examples=["@anya, @boris", "{{ n2.items }}"],
    )
    content: str = choice_field("Какие сообщения", _CONTENTS, "any")
    thread_id: str = template_field(
        "Только в топике или ветке поста (ID, пусто — везде)",
        default="",
        examples=["{{ n1.message.thread_id }}"],
    )
    limit: int = Field(default=500, ge=1, le=MAX_MESSAGES, title="Не больше сообщений")

    @field_validator("period")
    @classmethod
    def _known_period(cls, value: str) -> str:
        if value not in _PERIODS:
            raise ValueError("Выберите период из списка")
        return value

    @field_validator("content")
    @classmethod
    def _known_content(cls, value: str) -> str:
        if value not in _CONTENTS:
            raise ValueError("Выберите, какие сообщения нужны")
        return value

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Неизвестный часовой пояс, например Europe/Moscow") from error
        return value

    @field_validator("replies_to", "thread_id")
    @classmethod
    def _numeric(cls, value: str) -> str:
        text = value.strip()
        if text and not text.isdigit():
            raise ValueError("Нужен номер (ID), например 123")
        return text

    @model_validator(mode="after")
    def _range(self) -> "ReadHistoryV2Settings":
        if self.period == "range" and not self.date_from.strip():
            raise ValueError("Укажите, с какой даты читать")
        return self


class ReadHistoryV2Output(BlockOutput):
    """Output of ``telegram.read_history`` v2."""

    messages: list[TelegramMessage] = Field(
        default_factory=list, title="Сообщения (сначала новые)", description="{{ nX.messages }}"
    )
    count: int = Field(default=0, title="Сколько сообщений")
    authors: list[TelegramUser] = Field(
        default_factory=list, title="Кто писал", description="Без повторов, сначала недавние"
    )
    usernames: list[str] = Field(
        default_factory=list,
        title="Кто писал (@username)",
        description="Без повторов; у кого нет @username — нет в списке",
    )
    since: datetime = Field(title="С какого момента (UTC)")
    until: datetime = Field(title="По какой момент (UTC)")
    truncated: bool = Field(default=False, title="Сообщений больше предела — прочитаны новые")


class ReadHistoryV2(TelegramActionBlock[ReadHistoryV2Settings, ReadHistoryV2Output]):
    """Reads the messages of a chat for a period, with filters (an account only)."""

    type: ClassVar[str] = "telegram.read_history"
    version: ClassVar[int] = 2
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"timezone", "thread_id", "limit"})
    title: ClassVar[str] = "Сообщения чата за период"
    description: ClassVar[str] = (
        "Читает сообщения чата за последние часы, с прошлой проверки или с даты по дату: "
        "только ветку ответов, от нужных людей, кружки или фото. Только аккаунт Telegram."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_USER_CREDENTIAL
    timeout: ClassVar[float] = 120.0
    Settings = ReadHistoryV2Settings
    Output = ReadHistoryV2Output
    history_fields: ClassVar[frozenset[str]] = frozenset({"since", "until", "truncated"})

    async def call(
        self, bot: TelegramClient, settings: ReadHistoryV2Settings, ctx: ExecutionContext
    ) -> BlockResult[ReadHistoryV2Output]:
        """Read the period and filter it; «since the last check» remembers the end of the period.

        Raises:
            FatalError: Not an account, no such chat, or a wrong date.
            RetryableError: Telegram is unavailable.
        """
        chat = chat_ref(settings.chat)
        since, until = await _period(settings, ctx)
        raw = await bot.history(chat, since, settings.limit, until, int(settings.thread_id or 0))
        messages = [TelegramMessage.model_validate(m) for m in raw]
        if settings.replies_to:
            messages = _branch(messages, int(settings.replies_to))
        messages = [m for m in messages if _fits(m, settings)]
        if settings.period == "since_last":
            ctx.save_state({"until": until.isoformat()})
        authors = list({m.from_.id: m.from_ for m in messages if m.from_.id}.values())
        output = ReadHistoryV2Output(
            messages=messages,
            count=len(messages),
            authors=authors,
            usernames=[f"@{a.username}" for a in authors if a.username],
            since=since,
            until=until,
            truncated=len(raw) >= settings.limit,
        )
        return BlockResult(output)


async def _period(
    settings: ReadHistoryV2Settings, ctx: ExecutionContext
) -> tuple[datetime, datetime]:
    """Start (inclusive) and end (exclusive) of the period, UTC; at most :data:`MAX_HOURS`.

    Raises:
        FatalError: A date is not a date, or the start is not before the end.
    """
    # Whole seconds: Telegram dates are whole and the end is exclusive, so a message of this very
    # second goes to the next check instead of being lost between the two.
    now = datetime.now(UTC).replace(microsecond=0)
    oldest = now - timedelta(hours=MAX_HOURS)
    if settings.period == "hours":
        return now - timedelta(hours=settings.hours), now
    if settings.period == "since_last":
        state = await ctx.load_state() or {}
        try:
            last = datetime.fromisoformat(str(state["until"]))
        except (KeyError, ValueError):
            return now - timedelta(hours=settings.hours), now
        return max(last.astimezone(UTC), oldest), now
    zone = ZoneInfo(settings.timezone)
    start = parse_datetime(str(settings.date_from), zone).astimezone(UTC)
    end = parse_datetime(str(settings.date_to), zone).astimezone(UTC) if settings.date_to else now
    if start >= end:
        raise FatalError("Дата «С» должна быть раньше даты «По»")
    return max(start, oldest), min(end, now)


def _branch(messages: list[TelegramMessage], root: int) -> list[TelegramMessage]:
    """Replies to ``root`` at any depth, newest first.

    A reply answers the root or a reply already found; in a supergroup Telegram also gives the
    root of the chain (``thread_id``), so a reply to a reply counts even if the middle one is
    older than the period.
    """
    found: set[int] = {root}
    branch: list[TelegramMessage] = []
    for message in reversed(messages):  # oldest first: a parent comes before its replies
        if message.reply_to.message_id in found or message.thread_id == root:
            found.add(message.message_id)
            branch.append(message)
    return branch[::-1]


def _fits(message: TelegramMessage, settings: ReadHistoryV2Settings) -> bool:
    """The message is of the wanted kind and of one of the authors."""
    if settings.content != "any" and message.content != settings.content:
        return False
    if not settings.authors:
        return True
    author = message.from_
    return author.username.casefold() in settings.authors or str(author.id) in settings.authors
