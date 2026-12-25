"""Condition ``condition.boolean`` («Да или нет»): a yes/no field of a previous block."""

from typing import Any, ClassVar

from pydantic import field_validator

from allautimize.application.blocks.base import BlockResult, BlockSettings, template_field
from allautimize.application.blocks.conditions.base import (
    ConditionOutput,
    PureCondition,
    parse_bool,
    yes_no,
)

__all__ = ["CheckBoolean", "CheckBooleanSettings"]


class CheckBooleanSettings(BlockSettings):
    """Settings of ``condition.boolean``."""

    value: str = template_field(
        "Что проверяем",
        default="",
        examples=["{{ n1.has_photo }}"],
        description="Поле да/нет из прошлого блока: «Строка найдена», «В сообщении есть фото»",
    )

    @field_validator("value", mode="before")
    @classmethod
    def _bool_as_text(cls, value: Any) -> Any:
        """A whole template {{ n1.has_photo }} gives a boolean: keep it as «true»/«false»."""
        return ("true" if value else "false") if isinstance(value, bool) else value


class CheckBoolean(PureCondition[CheckBooleanSettings, ConditionOutput]):
    """Goes by «Да» if the value is yes («true», «да», «1»), by «Нет» otherwise."""

    type: ClassVar[str] = "condition.boolean"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Да или нет"
    description: ClassVar[str] = "Проверяет поле да/нет из прошлого блока, например «Есть фото»."
    Settings = CheckBooleanSettings
    Output = ConditionOutput

    def decide(self, settings: CheckBooleanSettings) -> BlockResult[ConditionOutput]:
        """Go by «Да» if the value means yes.

        Raises:
            FatalError: The value is neither yes nor no.
        """
        return yes_no(parse_bool(settings.value))
