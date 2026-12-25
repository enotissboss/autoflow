"""Condition ``condition.time`` («Время и день»): now is between two times on chosen weekdays."""

from collections.abc import Callable
from datetime import datetime
from datetime import time as day_time
from typing import ClassVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from allautimize.application.blocks.base import BlockResult, BlockSettings
from allautimize.application.blocks.conditions.base import ConditionOutput, PureCondition, yes_no

__all__ = ["TimeWindow", "TimeWindowSettings"]

#: str: Time of day ЧЧ:ММ.
_TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"


class TimeWindowSettings(BlockSettings):
    """Settings of ``condition.time``. A window over midnight (22:00–06:00) is allowed."""

    start: str = Field(default="09:00", pattern=_TIME_PATTERN, title="С (ЧЧ:ММ)")
    end: str = Field(default="18:00", pattern=_TIME_PATTERN, title="До (ЧЧ:ММ)")
    weekdays: list[int] = Field(
        default_factory=lambda: [1, 2, 3, 4, 5],
        title="Дни недели (1 — понедельник)",
        min_length=1,
        max_length=7,
    )
    timezone: str = Field(default="Europe/Moscow", title="Часовой пояс")

    @field_validator("weekdays")
    @classmethod
    def _days(cls, value: list[int]) -> list[int]:
        if any(day < 1 or day > 7 for day in value):
            raise ValueError("Дни недели — числа от 1 (понедельник) до 7 (воскресенье)")
        return sorted(set(value))

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Неизвестный часовой пояс") from error
        return value


class TimeWindow(PureCondition[TimeWindowSettings, ConditionOutput]):
    """«Рабочее время?»: now is within the window on one of the chosen days."""

    type: ClassVar[str] = "condition.time"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"timezone"})
    title: ClassVar[str] = "Время и день"
    description: ClassVar[str] = (
        "Проверяет, что сейчас между двумя временами в выбранные дни недели, в своём часовом поясе."
    )
    Settings = TimeWindowSettings
    Output = ConditionOutput

    def __init__(self, now: Callable[[], datetime] | None = None) -> None:
        """Init.

        Args:
            now: Clock (tests); by default the current UTC time.
        """
        self._now = now or (lambda: datetime.now(ZoneInfo("UTC")))

    def decide(self, settings: TimeWindowSettings) -> BlockResult[ConditionOutput]:
        """Go by «Да» inside the window."""
        local = self._now().astimezone(ZoneInfo(settings.timezone))
        start = day_time.fromisoformat(settings.start)
        end = day_time.fromisoformat(settings.end)
        moment = local.time().replace(second=0, microsecond=0)
        day = local.isoweekday()
        if start <= end:
            return yes_no(day in settings.weekdays and start <= moment < end)
        # Over midnight: the evening belongs to «day», the night after it — to the day before.
        if moment >= start:
            return yes_no(day in settings.weekdays)
        previous = 7 if day == 1 else day - 1
        return yes_no(moment < end and previous in settings.weekdays)
