"""Condition ``condition.text`` («Сравнить текст»): one check of a text, outputs «Да» / «Нет».

Replaces ``condition.text_contains`` (it stays in the registry for old schemas).
"""

from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockResult,
    BlockSettings,
    choice_field,
    template_field,
)
from allautimize.application.blocks.conditions.base import ConditionOutput, PureCondition, yes_no

__all__ = ["CompareText", "CompareTextSettings", "TEXT_OPERATORS"]

#: dict[str, str]: Operator → text for the user.
TEXT_OPERATORS = {
    "contains": "содержит",
    "equals": "равно",
    "starts_with": "начинается с",
    "ends_with": "заканчивается на",
    "empty": "пусто",
    "not_empty": "не пусто",
    "one_of": "одно из слов списка",
}
#: frozenset[str]: Operators that need no second value.
_NO_VALUE = frozenset({"empty", "not_empty"})


class CompareTextSettings(BlockSettings):
    """Settings of ``condition.text``."""

    value: str = template_field("Какой текст проверяем", default="", examples=["{{ n1.text }}"])
    operator: str = choice_field("Как сравнить", TEXT_OPERATORS, "contains")
    expected: str = template_field(
        "С чем сравнить",
        default="",
        description="Для «одно из слов списка» — слова через запятую или с новой строки",
    )
    case_sensitive: bool = Field(default=False, title="Учитывать регистр")

    @field_validator("operator")
    @classmethod
    def _known_operator(cls, value: str) -> str:
        if value not in TEXT_OPERATORS:
            raise ValueError("Выберите сравнение из списка")
        return value


class CompareText(PureCondition[CompareTextSettings, ConditionOutput]):
    """Compares a text: equals, contains, starts/ends with, empty, one of the words."""

    type: ClassVar[str] = "condition.text"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"case_sensitive"})
    title: ClassVar[str] = "Сравнить текст"
    description: ClassVar[str] = (
        "Сравнивает текст: равно, содержит, начинается с, пусто, одно из слов. Выходы «Да» и «Нет»."
    )
    Settings = CompareTextSettings
    Output = ConditionOutput

    def decide(self, settings: CompareTextSettings) -> BlockResult[ConditionOutput]:
        """Go by «Да» if the check holds."""
        op = settings.operator
        value = settings.value.strip()
        if op in _NO_VALUE:
            return yes_no((value == "") == (op == "empty"))
        expected = settings.expected.strip()
        if not settings.case_sensitive:
            value, expected = value.casefold(), expected.casefold()
        if op == "one_of":
            words = {w.strip() for w in expected.replace("\n", ",").split(",") if w.strip()}
            return yes_no(value in words)
        if op == "equals":
            return yes_no(value == expected)
        if op == "starts_with":
            return yes_no(value.startswith(expected))
        if op == "ends_with":
            return yes_no(value.endswith(expected))
        return yes_no(expected in value)
