"""Condition ``condition.all_any`` («Несколько условий»): up to 5 checks joined by «и» or «или»."""

from typing import Any, ClassVar

from pydantic import BaseModel, Field, field_validator

from allautimize.application.blocks.base import (
    BlockResult,
    BlockSettings,
    choice_field,
    template_field,
)
from allautimize.application.blocks.conditions.base import ConditionOutput, PureCondition, yes_no
from allautimize.application.blocks.conditions.number import CompareNumber
from allautimize.application.blocks.conditions.text import TEXT_OPERATORS, CompareText

__all__ = ["AllAny", "AllAnySettings", "CHECK_OPERATORS", "MAX_CHECKS"]

#: int: Most checks in one block: more is a ladder, better split it.
MAX_CHECKS = 5
#: dict[str, str]: Number operators of a check (prefixed, so they do not clash with the text ones).
_NUMBER_OPERATORS = {"num_gt": "число больше", "num_lt": "число меньше", "num_eq": "число равно"}
#: dict[str, str]: Operator of one check → text for the user.
CHECK_OPERATORS = {**TEXT_OPERATORS, **_NUMBER_OPERATORS}
_MODES = {"all": "все условия (и)", "any": "любое из условий (или)"}


class Check(BaseModel):
    """One check: what, how, with what."""

    value: str = template_field("Что проверяем", default="")
    operator: str = choice_field("Как", CHECK_OPERATORS, "contains")
    expected: str = template_field("С чем", default="")

    @field_validator("value", "expected", mode="before")
    @classmethod
    def _as_text(cls, value: Any) -> Any:
        return ("true" if value else "false") if isinstance(value, bool) else value

    @field_validator("operator")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in CHECK_OPERATORS:
            raise ValueError("Выберите сравнение из списка")
        return value


class AllAnySettings(BlockSettings):
    """Settings of ``condition.all_any``."""

    mode: str = choice_field("Когда «Да»", _MODES, "all")
    checks: list[Check] = Field(min_length=1, max_length=MAX_CHECKS, title="Проверки")

    @field_validator("mode")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _MODES:
            raise ValueError("Выберите вариант из списка")
        return value


class AllAny(PureCondition[AllAnySettings, ConditionOutput]):
    """Several checks at once, so the schema is not a ladder of conditions."""

    type: ClassVar[str] = "condition.all_any"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Несколько условий"
    description: ClassVar[str] = "До 5 проверок сразу: все через «и» или любая через «или»."
    Settings = AllAnySettings
    Output = ConditionOutput

    def __init__(self) -> None:
        """Init: the single conditions do the checks."""
        self._text = CompareText()
        self._number = CompareNumber()

    def decide(self, settings: AllAnySettings) -> BlockResult[ConditionOutput]:
        """«Да» if all (or any) checks hold.

        Raises:
            FatalError: A number check got not a number.
        """
        results = (self._check(check) for check in settings.checks)
        return yes_no(all(results) if settings.mode == "all" else any(results))

    def _check(self, check: Check) -> bool:
        if check.operator in _NUMBER_OPERATORS:
            raw = {"value": check.value, "operator": check.operator[4:], "number": check.expected}
            return self._number.decide(self._number.parse_settings(raw)).output.matched
        raw = {"value": check.value, "operator": check.operator, "expected": check.expected}
        return self._text.decide(self._text.parse_settings(raw)).output.matched
