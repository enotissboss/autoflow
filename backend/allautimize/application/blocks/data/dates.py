"""Data block ``data.datetime`` («Дата и время»): now, plus/minus, difference, formats."""

import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import ClassVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    choice_field,
    template_field,
)
from allautimize.application.blocks.conditions.base import parse_number
from allautimize.application.blocks.data.base import DataBlock, DataSettings

__all__ = ["DateTimeBlock", "DateTimeSettings", "DATE_ACTIONS", "parse_datetime"]

DATE_ACTIONS = {
    "now": "текущая дата и время",
    "shift": "прибавить или вычесть",
    "diff": "разница двух дат",
    "format": "показать дату по-русски",
}
UNITS = {"minutes": "минут", "hours": "часов", "days": "дней", "weeks": "недель"}
_RU_DATE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})(?:[ ,T]+(\d{1,2}):(\d{2}))?$")


def parse_datetime(value: str, zone: ZoneInfo) -> datetime:
    """A date from data: ISO («2026-10-23T14:05»), «23.10.2026 14:05» or seconds since 1970.

    Raises:
        FatalError: Not a date.
    """
    text = value.strip()
    if text.isdigit():
        return datetime.fromtimestamp(int(text), UTC).astimezone(zone)
    found = _RU_DATE.match(text)
    if found:
        day, month, year, hour, minute = found.groups()
        full_year = int(year) + (2000 if len(year) == 2 else 0)
        try:
            return datetime(
                full_year, int(month), int(day), int(hour or 0), int(minute or 0), tzinfo=zone
            )
        except ValueError as error:
            raise FatalError(f"«{text}» — нет такой даты") from error
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise FatalError(
            f"«{text[:40] or 'пусто'}» — не дата (нужно 23.10.2026 или 2026-10-23)"
        ) from error
    return parsed.replace(tzinfo=zone) if parsed.tzinfo is None else parsed.astimezone(zone)


class DateTimeSettings(DataSettings):
    """Settings of ``data.datetime``."""

    action: str = choice_field("Что сделать", DATE_ACTIONS, "now")
    date: str = template_field(
        "Дата", default="", description="Пусто — сейчас", examples=["{{ n1.message.date }}"]
    )
    amount: str = template_field("Сколько (минус — вычесть)", default="1")
    unit: str = choice_field("Чего", UNITS, "days")
    date_to: str = template_field("Вторая дата (для разницы)", default="")
    timezone: str = Field(default="Europe/Moscow", title="Часовой пояс")

    @field_validator("action")
    @classmethod
    def _known_action(cls, value: str) -> str:
        if value not in DATE_ACTIONS:
            raise ValueError("Выберите действие из списка")
        return value

    @field_validator("unit")
    @classmethod
    def _known_unit(cls, value: str) -> str:
        if value not in UNITS:
            raise ValueError("Выберите единицу из списка")
        return value

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("Неизвестный часовой пояс") from error
        return value


class DateTimeOutput(BlockOutput):
    """Output of ``data.datetime``."""

    date: str = Field(title="Дата", examples=["23.10.2026"])
    time: str = Field(title="Время", examples=["14:05"])
    datetime_text: str = Field(title="Дата и время", examples=["23.10.2026 14:05"])
    iso: str = Field(title="Дата в формате ISO")
    weekday: int = Field(title="День недели (1 — понедельник)")
    difference: float | None = Field(default=None, title="Разница (в выбранных единицах)")


class DateTimeBlock(DataBlock[DateTimeSettings, DateTimeOutput]):
    """Current date, plus or minus, difference of two dates, Russian format."""

    type: ClassVar[str] = "data.datetime"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"timezone"})
    title: ClassVar[str] = "Дата и время"
    description: ClassVar[str] = (
        "Текущая дата, прибавить или вычесть, разница двух дат, вид «23.10.2026»."
    )
    Settings = DateTimeSettings
    Output = DateTimeOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"date", "datetime_text", "iso", "time"})

    def __init__(self, now: Callable[[], datetime] | None = None) -> None:
        """Init.

        Args:
            now: Clock (tests); by default the current UTC time.
        """
        self._now = now or (lambda: datetime.now(UTC))

    async def run(
        self, settings: DateTimeSettings, ctx: ExecutionContext
    ) -> BlockResult[DateTimeOutput]:
        """Count the date.

        Raises:
            FatalError: Not a date or not a number.
        """
        zone = ZoneInfo(settings.timezone)
        base = (
            parse_datetime(settings.date, zone)
            if settings.date.strip()
            else self._now().astimezone(zone)
        )
        step = timedelta(**{settings.unit: 1})
        difference = None
        if settings.action == "shift":
            base = base + step * parse_number(settings.amount, "Сколько")
        elif settings.action == "diff":
            other = (
                parse_datetime(settings.date_to, zone) if settings.date_to.strip() else self._now()
            )
            difference = (other - base) / step
        output = DateTimeOutput(
            date=base.strftime("%d.%m.%Y"),
            time=base.strftime("%H:%M"),
            datetime_text=base.strftime("%d.%m.%Y %H:%M"),
            iso=base.isoformat(timespec="minutes"),
            weekday=base.isoweekday(),
            difference=round(difference, 2) if difference is not None else None,
        )
        return BlockResult(output)
