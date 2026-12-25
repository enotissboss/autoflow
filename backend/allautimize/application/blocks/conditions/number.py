"""Condition ``condition.number`` («Сравнить число»): greater, less, equal, between."""

from typing import ClassVar

from pydantic import field_validator

from allautimize.application.blocks.base import (
    BlockResult,
    BlockSettings,
    choice_field,
    template_field,
)
from allautimize.application.blocks.conditions.base import (
    ConditionOutput,
    PureCondition,
    parse_number,
    yes_no,
)

__all__ = ["CompareNumber", "CompareNumberSettings", "NUMBER_OPERATORS"]

#: dict[str, str]: Operator → text for the user.
NUMBER_OPERATORS = {
    "gt": "больше",
    "gte": "больше или равно",
    "lt": "меньше",
    "lte": "меньше или равно",
    "eq": "равно",
    "between": "между (включительно)",
}


class CompareNumberSettings(BlockSettings):
    """Settings of ``condition.number``: the values are texts, «1 200,50» is a number too."""

    value: str = template_field(
        "Какое число проверяем", default="", examples=["{{ n2.row_count }}"]
    )
    operator: str = choice_field("Как сравнить", NUMBER_OPERATORS, "gt")
    number: str = template_field("С чем сравнить", default="0")
    number_to: str = template_field("До (для «между»)", default="")

    @field_validator("operator")
    @classmethod
    def _known_operator(cls, value: str) -> str:
        if value not in NUMBER_OPERATORS:
            raise ValueError("Выберите сравнение из списка")
        return value


class CompareNumber(PureCondition[CompareNumberSettings, ConditionOutput]):
    """Compares a number with another one or with a range."""

    type: ClassVar[str] = "condition.number"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Сравнить число"
    description: ClassVar[str] = (
        "Сравнивает число: больше, меньше, равно, между. Текст «1 200,50» тоже число."
    )
    Settings = CompareNumberSettings
    Output = ConditionOutput

    def decide(self, settings: CompareNumberSettings) -> BlockResult[ConditionOutput]:
        """Go by «Да» if the comparison holds.

        Raises:
            FatalError: A value is not a number.
        """
        value = parse_number(settings.value, "Проверяемое число")
        number = parse_number(settings.number, "С чем сравнить")
        op = settings.operator
        if op == "between":
            upper = parse_number(settings.number_to, "До")
            low, high = sorted((number, upper))
            return yes_no(low <= value <= high)
        return yes_no(
            {
                "gt": value > number,
                "gte": value >= number,
                "lt": value < number,
                "lte": value <= number,
                "eq": value == number,
            }[op]
        )
