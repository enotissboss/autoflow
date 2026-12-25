"""Condition ``condition.date_in_text`` («Дата в тексте»): the text has yesterday's (today's…) date.

Dates are written in many ways — 25.10, 25.10.26, 25.10.2026, «25 октября» — all of them count.
"""

from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockResult,
    BlockSettings,
    choice_field,
    template_field,
)
from allautimize.application.blocks.conditions.base import ConditionOutput, PureCondition
from allautimize.application.blocks.data.textmatch import DAY_CHOICES, has_date, target_day
from allautimize.application.blocks.values import TextValue

__all__ = ["DateInText", "DateInTextSettings", "DateInTextOutput"]


class DateInTextSettings(BlockSettings):
    """Settings of ``condition.date_in_text``."""

    text: TextValue = template_field(
        "Текст", default="", examples=["{{ n1.text }}"], description="Где искать дату"
    )
    which: str = choice_field("Какая дата", DAY_CHOICES, "yesterday")
    custom_date: str = template_field(
        "Дата (для «Указанная дата»)", default="", examples=["2026-10-25"]
    )
    utc_offset: int = Field(default=3, ge=-12, le=14, title="Часовой пояс, UTC+ (Москва — 3)")

    @field_validator("which")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in DAY_CHOICES:
            raise ValueError("Выберите вариант из списка")
        return value


class DateInTextOutput(ConditionOutput):
    """Output of ``condition.date_in_text``."""

    date: str = Field(default="", title="Искомая дата (ДД.ММ.ГГГГ)")


class DateInText(PureCondition[DateInTextSettings, DateInTextOutput]):
    """Goes by «Да» if the text has the date in any of its ways."""

    type: ClassVar[str] = "condition.date_in_text"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"utc_offset"})
    title: ClassVar[str] = "Дата в тексте"
    description: ClassVar[str] = (
        "Проверяет, есть ли в тексте вчерашняя (сегодняшняя, заданная) дата в любом виде: "
        "25.10, 25.10.2026, «25 октября»."
    )
    Settings = DateInTextSettings
    Output = DateInTextOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"date"})

    def decide(self, settings: DateInTextSettings) -> BlockResult[DateInTextOutput]:
        """«Да» if the date is in the text.

        Raises:
            FatalError: The typed date is not a date.
        """
        day = target_day(settings.which, settings.custom_date, settings.utc_offset)
        matched = has_date(settings.text, day)
        output = DateInTextOutput(matched=matched, date=day.strftime("%d.%m.%Y"))
        return BlockResult(output, "true" if matched else "false")
