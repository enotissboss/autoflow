"""Condition ``condition.switch`` («Развилка»): an output for every value plus «Другое»."""

from typing import Any, ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    BlockSettings,
    Port,
    PortOptions,
    template_field,
)
from allautimize.application.blocks.conditions.base import PureCondition

__all__ = ["Switch", "SwitchSettings", "OTHER_PORT", "MAX_CASES"]

#: str: Output when no value fits.
OTHER_PORT = "other"
#: int: Most values: more outputs do not fit on the block.
MAX_CASES = 10


class SwitchSettings(BlockSettings):
    """Settings of ``condition.switch``."""

    value: str = template_field("Что проверяем", default="", examples=["{{ n2.text }}"])
    cases: list[str] = Field(
        min_length=1,
        max_length=MAX_CASES,
        title="Варианты (выход на каждый)",
        examples=[["Жалоба", "Вопрос", "Заказ"]],
    )
    case_sensitive: bool = Field(default=False, title="Учитывать регистр")

    @field_validator("value", mode="before")
    @classmethod
    def _as_text(cls, value: Any) -> Any:
        return ("true" if value else "false") if isinstance(value, bool) else value


class SwitchOutput(BlockOutput):
    """Output of ``condition.switch``."""

    matched: str = Field(default="", title="Совпавший вариант")


class Switch(PureCondition[SwitchSettings, SwitchOutput]):
    """Goes by the output of the value that equals the checked one, otherwise by «Другое»."""

    type: ClassVar[str] = "condition.switch"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"case_sensitive"})
    title: ClassVar[str] = "Развилка"
    description: ClassVar[str] = (
        "Выход на каждое значение («Жалоба», «Вопрос», «Заказ») и «Другое»."
    )
    ports: ClassVar[tuple[Port, ...]] = (Port(OTHER_PORT, "Другое"),)
    port_options: ClassVar[PortOptions | None] = PortOptions(
        "cases", "case_", (Port(OTHER_PORT, "Другое"),), MAX_CASES
    )
    Settings = SwitchSettings
    Output = SwitchOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"matched"})

    def decide(self, settings: SwitchSettings) -> BlockResult[SwitchOutput]:
        """The first value equal to the checked one (spaces around do not matter)."""
        value = settings.value.strip()
        for i, case in enumerate(settings.cases):
            a, b = value, case.strip()
            if not settings.case_sensitive:
                a, b = a.casefold(), b.casefold()
            if a == b:
                return BlockResult(SwitchOutput(matched=case), f"case_{i + 1}")
        return BlockResult(SwitchOutput(), OTHER_PORT)
