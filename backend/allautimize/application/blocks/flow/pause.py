"""Block ``flow.pause`` («Пауза»): waits N minutes or until a time of day, up to 7 days."""

from collections.abc import Callable
from datetime import UTC, datetime
from datetime import time as day_time
from datetime import timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    DEFAULT_PORT,
    MAX_WAIT,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    Port,
    TriggerEvent,
    TriggerKind,
    WaitBlock,
    WaitFor,
    choice_field,
)

__all__ = ["Pause", "PauseSettings"]

_MODES = {"minutes": "N минут", "until": "до времени"}
#: str: Time of day ЧЧ:ММ.
_TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"


class PauseSettings(BlockSettings):
    """Settings of ``flow.pause``."""

    mode: str = choice_field("Как ждать", _MODES, "minutes")
    minutes: int = Field(
        default=10, ge=1, le=int(MAX_WAIT.total_seconds() // 60), title="Сколько минут"
    )
    until: str = Field(default="09:00", pattern=_TIME_PATTERN, title="До какого времени (ЧЧ:ММ)")
    timezone: str = Field(default="Europe/Moscow", title="Часовой пояс")

    @field_validator("mode")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _MODES:
            raise ValueError("Выберите вариант из списка")
        return value

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Неизвестный часовой пояс") from error
        return value


class PauseOutput(BlockOutput):
    """Output of ``flow.pause``."""

    waited_until: str = Field(default="", title="Ждали до")


class Pause(WaitBlock[PauseSettings, PauseOutput]):
    """Pauses the run for N minutes or until the next time of day; then goes on."""

    type: ClassVar[str] = "flow.pause"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"timezone"})
    title: ClassVar[str] = "Пауза"
    description: ClassVar[str] = (
        "Ждёт N минут или до указанного времени (до 7 суток), потом идёт дальше."
    )
    ports: ClassVar[tuple[Port, ...]] = (Port(DEFAULT_PORT, "Далее"),)
    Settings = PauseSettings
    Output = PauseOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"waited_until"})

    def __init__(self, now: Callable[[], datetime] | None = None) -> None:
        """Init.

        Args:
            now: Clock (tests); by default the current UTC time.
        """
        self._now = now or (lambda: datetime.now(UTC))

    def delay(self, settings: PauseSettings) -> timedelta:
        """How long to wait from now."""
        if settings.mode == "minutes":
            return timedelta(minutes=settings.minutes)
        zone = ZoneInfo(settings.timezone)
        local = self._now().astimezone(zone)
        target = datetime.combine(local.date(), day_time.fromisoformat(settings.until), zone)
        if target <= local:
            target += timedelta(days=1)
        return target - local

    async def wait_for(self, settings: PauseSettings, ctx: ExecutionContext) -> WaitFor:
        """No event: only the deadline."""
        return WaitFor(TriggerKind.TIMER, None, min(self.delay(settings), MAX_WAIT))

    def on_event(
        self, settings: PauseSettings, event: TriggerEvent
    ) -> BlockResult[PauseOutput] | None:
        """A pause is not ended by events."""
        return None

    def on_timeout(self, settings: PauseSettings) -> BlockResult[PauseOutput]:
        """The time has come: go on."""
        return BlockResult(PauseOutput(waited_until=self._now().isoformat(timespec="minutes")))
