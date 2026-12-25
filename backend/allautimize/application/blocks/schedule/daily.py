"""Trigger ``schedule.daily``: every day (or on chosen days of the week) at set times.

v1 — one time a day; v2 (Р4) — a list of times, e.g. 09:00, 13:00, 18:00. v1 stays in the
registry: nodes of v1 keep working.
"""

from datetime import datetime
from datetime import time as day_time
from datetime import timedelta
from typing import Annotated, Any, ClassVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockSettings,
    ScheduleTriggerBlock,
    TriggerEvent,
    TriggerKind,
)

__all__ = [
    "DailySchedule",
    "DailyScheduleSettings",
    "DailyScheduleOutput",
    "DailyScheduleV2",
    "DailyScheduleV2Settings",
]

#: str: Time of day ЧЧ:ММ.
_TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"

#: int: Days to look ahead for the next moment (a week covers any set of weekdays).
_LOOKAHEAD_DAYS = 8


class DailyScheduleSettings(BlockSettings):
    """Settings of ``schedule.daily``."""

    time: str = Field(
        default="09:00",
        title="Время (ЧЧ:ММ)",
        pattern=_TIME_PATTERN,
    )
    timezone: str = Field(default="Europe/Moscow", title="Часовой пояс")
    weekdays: list[Annotated[int, Field(ge=1, le=7)]] = Field(
        default_factory=list,
        title="Дни недели: 1 — понедельник … 7 — воскресенье (пусто — каждый день)",
    )

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        """The time zone must be known to the IANA database."""
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Неизвестный часовой пояс") from error
        return value

    @property
    def zone(self) -> ZoneInfo:
        """Time zone of the schedule."""
        return ZoneInfo(self.timezone)

    @property
    def at(self) -> day_time:
        """Time of day of the schedule."""
        hours, minutes = self.time.split(":")
        return day_time(int(hours), int(minutes))


class DailyScheduleOutput(BlockOutput):
    """Output of ``schedule.daily``."""

    scheduled_at: datetime = Field(title="Плановое время срабатывания")
    date: str = Field(title="Дата (ГГГГ-ММ-ДД)")
    time: str = Field(title="Время (ЧЧ:ММ)")
    weekday: int = Field(title="День недели (1 — понедельник)")


class DailySchedule(ScheduleTriggerBlock[DailyScheduleSettings, DailyScheduleOutput]):
    """Starts the automation by the schedule."""

    type: ClassVar[str] = "schedule.daily"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"weekdays", "timezone"})
    title: ClassVar[str] = "По расписанию"
    description: ClassVar[str] = "Запускает автоматизацию каждый день в указанное время."
    Settings = DailyScheduleSettings
    Output = DailyScheduleOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"date", "scheduled_at", "time"})

    def next_fire_at(self, settings: DailyScheduleSettings, after: datetime) -> datetime:
        """First moment of the schedule strictly after ``after``.

        Args:
            settings: Settings of the trigger.
            after: Aware datetime.

        Returns:
            Aware datetime in the time zone of the schedule.
        """
        local = after.astimezone(settings.zone)
        for days in range(_LOOKAHEAD_DAYS):
            day = local.date() + timedelta(days=days)
            moment = datetime.combine(day, settings.at, tzinfo=settings.zone)
            if moment > local and self._day_fits(settings, moment):
                return moment
        raise ValueError("Schedule has no moments in a week.")  # weekdays are 1..7

    def matches(
        self, settings: DailyScheduleSettings, event: TriggerEvent
    ) -> DailyScheduleOutput | None:
        """A tick of the scheduler fits if it is for a day of the schedule.

        ``event.payload`` is ``{"scheduled_at": <ISO datetime>}``.
        """
        if event.kind != TriggerKind.SCHEDULE:
            return None
        scheduled = datetime.fromisoformat(str(event.payload["scheduled_at"]))
        local = scheduled.astimezone(settings.zone)
        if not self._day_fits(settings, local):
            return None
        return self._output(local)

    @staticmethod
    def _day_fits(settings: DailyScheduleSettings, moment: datetime) -> bool:
        """The day of the week is in the schedule."""
        return not settings.weekdays or moment.isoweekday() in settings.weekdays

    @staticmethod
    def _output(local: datetime) -> DailyScheduleOutput:
        """Output for a moment of the schedule."""
        data: dict[str, Any] = {
            "scheduled_at": local,
            "date": local.date().isoformat(),
            "time": local.strftime("%H:%M"),
            "weekday": local.isoweekday(),
        }
        return DailyScheduleOutput.model_validate(data)


def _weekday_fits(weekdays: list[int], moment: datetime) -> bool:
    """The day of the week is in the schedule (empty list — every day)."""
    return not weekdays or moment.isoweekday() in weekdays


class DailyScheduleV2Settings(BlockSettings):
    """Settings of ``schedule.daily`` v2: several times a day."""

    times: list[Annotated[str, Field(pattern=_TIME_PATTERN)]] = Field(
        default_factory=lambda: ["09:00"],
        min_length=1,
        max_length=24,
        title="Время запуска (ЧЧ:ММ), можно несколько",
    )
    timezone: str = Field(default="Europe/Moscow", title="Часовой пояс")
    weekdays: list[Annotated[int, Field(ge=1, le=7)]] = Field(
        default_factory=list,
        title="Дни недели: 1 — понедельник … 7 — воскресенье (пусто — каждый день)",
    )

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        """The time zone must be known to the IANA database."""
        return DailyScheduleSettings._known_timezone(value)

    @property
    def zone(self) -> ZoneInfo:
        """Time zone of the schedule."""
        return ZoneInfo(self.timezone)

    @property
    def moments(self) -> list[day_time]:
        """Times of day, sorted, without repeats."""
        return sorted({day_time(int(t[:2]), int(t[3:])) for t in self.times})


class DailyScheduleV2(ScheduleTriggerBlock[DailyScheduleV2Settings, DailyScheduleOutput]):
    """Starts the automation by the schedule, several times a day."""

    type: ClassVar[str] = "schedule.daily"
    version: ClassVar[int] = 2
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"weekdays", "timezone"})
    title: ClassVar[str] = "По расписанию"
    description: ClassVar[str] = (
        "Запускает автоматизацию каждый день (или в выбранные дни) в одно или несколько времён."
    )
    Settings = DailyScheduleV2Settings
    Output = DailyScheduleOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"date", "scheduled_at", "time"})

    def next_fire_at(self, settings: DailyScheduleV2Settings, after: datetime) -> datetime:
        """First moment of the schedule strictly after ``after`` (aware, in the zone)."""
        local = after.astimezone(settings.zone)
        for days in range(_LOOKAHEAD_DAYS):
            day = local.date() + timedelta(days=days)
            for at in settings.moments:
                moment = datetime.combine(day, at, tzinfo=settings.zone)
                if moment > local and _weekday_fits(settings.weekdays, moment):
                    return moment
        raise ValueError("Schedule has no moments in a week.")  # weekdays are 1..7

    def matches(
        self, settings: DailyScheduleV2Settings, event: TriggerEvent
    ) -> DailyScheduleOutput | None:
        """A tick of the scheduler fits if it is for a day of the schedule."""
        if event.kind != TriggerKind.SCHEDULE:
            return None
        scheduled = datetime.fromisoformat(str(event.payload["scheduled_at"]))
        local = scheduled.astimezone(settings.zone)
        if not _weekday_fits(settings.weekdays, local):
            return None
        return DailySchedule._output(local)
