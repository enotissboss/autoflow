"""Data blocks with numbers: ``data.math`` («Посчитать») and ``data.random`` («Случайное»)."""

import random
from typing import ClassVar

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
from allautimize.application.blocks.data.base import DataBlock, DataSettings, format_number

__all__ = ["Calculate", "CalculateSettings", "RandomValue", "RandomSettings", "MATH_OPERATIONS"]

#: dict[str, str]: Operation → text for the user.
MATH_OPERATIONS = {
    "add": "A + B",
    "sub": "A − B",
    "mul": "A × B",
    "div": "A ÷ B",
    "mod": "остаток от A ÷ B",
    "percent": "B процентов от A",
}


class CalculateSettings(DataSettings):
    """Settings of ``data.math``: numbers as texts, «1 200,50» is a number too."""

    a: str = template_field("Число A", default="0", examples=["{{ n3.row.Сумма }}"])
    operation: str = choice_field("Действие", MATH_OPERATIONS, "add")
    b: str = template_field("Число B", default="0")
    digits: int = Field(default=2, ge=0, le=10, title="Знаков после запятой")

    @field_validator("operation")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in MATH_OPERATIONS:
            raise ValueError("Выберите действие из списка")
        return value


class CalculateOutput(BlockOutput):
    """Output of ``data.math``."""

    result: float = Field(title="Результат")
    text: str = Field(title="Результат текстом", examples=["1200,5"])


class Calculate(DataBlock[CalculateSettings, CalculateOutput]):
    """Two numbers and an operation: + − × ÷, remainder, percent; rounded."""

    type: ClassVar[str] = "data.math"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"digits"})
    title: ClassVar[str] = "Посчитать"
    description: ClassVar[str] = "Считает два числа: + − × ÷, остаток, процент. С округлением."
    Settings = CalculateSettings
    Output = CalculateOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"text"})

    async def run(
        self, settings: CalculateSettings, ctx: ExecutionContext
    ) -> BlockResult[CalculateOutput]:
        """Count.

        Raises:
            FatalError: Not a number; division by zero.
        """
        a = parse_number(settings.a, "Число A")
        b = parse_number(settings.b, "Число B")
        op = settings.operation
        if op in ("div", "mod") and b == 0:
            raise FatalError("Деление на ноль: число B равно 0")
        result = {
            "add": a + b,
            "sub": a - b,
            "mul": a * b,
            "div": a / b if b else 0.0,
            "mod": a % b if b else 0.0,
            "percent": a * b / 100,
        }[op]
        result = round(result, settings.digits)
        return BlockResult(CalculateOutput(result=result, text=format_number(result)))


RANDOM_MODES = {"number": "число в пределах", "choice": "один вариант из списка"}


class RandomSettings(DataSettings):
    """Settings of ``data.random``."""

    mode: str = choice_field("Что выбрать", RANDOM_MODES, "number")
    minimum: str = template_field("От", default="1")
    maximum: str = template_field("До", default="100")
    options: list[str] = template_field("Варианты", default_factory=list, max_length=50)

    @field_validator("mode")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in RANDOM_MODES:
            raise ValueError("Выберите вариант из списка")
        return value


class RandomOutput(BlockOutput):
    """Output of ``data.random``."""

    value: str = Field(title="Случайное значение")


class RandomValue(DataBlock[RandomSettings, RandomOutput]):
    """A whole number in a range, or one option of a list."""

    type: ClassVar[str] = "data.random"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Случайное"
    description: ClassVar[str] = "Случайное целое число в пределах или один вариант из списка."
    Settings = RandomSettings
    Output = RandomOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"value"})

    async def run(
        self, settings: RandomSettings, ctx: ExecutionContext
    ) -> BlockResult[RandomOutput]:
        """Choose.

        Raises:
            FatalError: No options; the bounds are not numbers.
        """
        if settings.mode == "choice":
            options = [o for o in settings.options if o.strip()]
            if not options:
                raise FatalError("Добавьте хотя бы один вариант")
            return BlockResult(RandomOutput(value=random.choice(options)))  # noqa: S311
        low = int(parse_number(settings.minimum, "От"))
        high = int(parse_number(settings.maximum, "До"))
        low, high = sorted((low, high))
        return BlockResult(RandomOutput(value=str(random.randint(low, high))))  # noqa: S311
