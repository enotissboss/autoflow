"""Trigger ``schedule.interval`` («Регулярно»): every N minutes or hours, maybe in working hours."""

from datetime import datetime
from datetime import time as day_time
from datetime import timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockSettings,
    ScheduleTriggerBlock,
    TriggerEvent,
    TriggerKind,
    choice_field,
)
from allautimize.application.blocks.schedule.daily import DailySchedule, DailyScheduleOutput

__all__ = ["IntervalSchedule", "IntervalScheduleSettings", "MIN_INTERVAL_MINUTES"]

#: int: Not more often than once in 5 minutes: runs cost limits and the history.
MIN_INTERVAL_MINUTES = 5
#: str: Time of day ЧЧ:ММ.
_TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"
_UNITS = {"minutes": "минут", "hours": "часов"}
#: int: Days to look ahead for the next moment.
_LOOKAHEAD_DAYS = 8


class IntervalScheduleSettings(BlockSettings):
    """Settings of ``schedule.interval``; moments count from midnight: 15 min — :00, :15…"""

    every: int = Field(default=30, ge=1, le=1440, title="Каждые")
    unit: str = choice_field("Чего", _UNITS, "minutes")
    work_hours_only: bool = Field(default=False, title="Только в рабочее время")
    start: str = Field(default="09:00", pattern=_TIME_PATTERN, title="Рабочее время с")
    end: str = Field(default="18:00", pattern=_TIME_PATTERN, title="до")
    weekdays: list[int] = Field(
        default_factory=lambda: [1, 2, 3, 4, 5], title="Рабочие дни (1 — понедельник)", max_length=7
    )
    timezone: str = Field(default="Europe/Moscow", title="Часовой пояс")

    @field_validator("unit")
    @classmethod
    def _known_unit(cls, value: str) -> str:
        if value not in _UNITS:
            raise ValueError("Выберите минуты или часы")
        return value

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Неизвестный часовой пояс") from error
        return value

    @property
    def step(self) -> timedelta:
        """Interval, not shorter than :data:`MIN_INTERVAL_MINUTES`."""
        minutes = self.every * (60 if self.unit == "hours" else 1)
        return timedelta(minutes=max(minutes, MIN_INTERVAL_MINUTES))

    @property
    def zone(self) -> ZoneInfo:
        """Time zone of the schedule."""
        return ZoneInfo(self.timezone)

    def fits(self, local: datetime) -> bool:
        """The moment is inside the working hours (or any moment without them)."""
        if not self.work_hours_only:
            return True
        start, end = day_time.fromisoformat(self.start), day_time.fromisoformat(self.end)
        in_day = not self.weekdays or local.isoweekday() in self.weekdays
        return in_day and start <= local.time() < end


class IntervalSchedule(ScheduleTriggerBlock[IntervalScheduleSettings, DailyScheduleOutput]):
    """Starts the automation every N minutes or hours."""

    type: ClassVar[str] = "schedule.interval"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "work_hours_only",
            "start",
            "end",
            "weekdays",
            "timezone",
        }
    )
    title: ClassVar[str] = "Регулярно"
    description: ClassVar[str] = (
        "Запускает автоматизацию каждые N минут или часов, можно только в рабочее время. "
        "Не чаще раза в 5 минут."
    )
    Settings = IntervalScheduleSettings
    Output = DailyScheduleOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"date", "scheduled_at", "time"})

    def next_fire_at(self, settings: IntervalScheduleSettings, after: datetime) -> datetime:
        """First moment strictly after ``after``: a multiple of the step from local midnight."""
        local = after.astimezone(settings.zone)
        step = settings.step
        for days in range(_LOOKAHEAD_DAYS):
            midnight = datetime.combine(
                local.date() + timedelta(days=days), day_time(), settings.zone
            )
            moment = midnight
            if days == 0:
                passed = (local - midnight) // step + 1
                moment = midnight + step * passed
            while moment.date() == midnight.date():
                if moment > local and settings.fits(moment):
                    return moment
                moment += step
        raise ValueError("Interval schedule has no moments in a week.")

    def matches(
        self, settings: IntervalScheduleSettings, event: TriggerEvent
    ) -> DailyScheduleOutput | None:
        """A tick of the scheduler fits inside the working hours."""
        if event.kind != TriggerKind.SCHEDULE:
            return None
        local = datetime.fromisoformat(str(event.payload["scheduled_at"])).astimezone(settings.zone)
        if not settings.fits(local):
            return None
        return DailySchedule._output(local)
