"""Values between runs: ``data.remember`` («Запомнить») and ``data.recall`` («Взять значение»).

Counters, the last answer, who already wrote. A value belongs to its automation; adding to a
number is atomic in the database, so two executor replicas do not lose steps of a counter.
"""

from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    choice_field,
    template_field,
)
from allautimize.application.blocks.conditions.base import parse_number
from allautimize.application.blocks.data.base import DataBlock, DataSettings

__all__ = ["Remember", "RememberSettings", "Recall", "RecallSettings", "MAX_KEY", "MAX_VALUE"]

MAX_KEY = 100
MAX_VALUE = 4000
_ACTIONS = {"set": "запомнить значение", "add": "прибавить к числу"}


def _key(value: str) -> str:
    key = value.strip()
    if not key:
        raise ValueError("Укажите название значения")
    return key


class RememberSettings(DataSettings):
    """Settings of ``data.remember``."""

    key: str = template_field("Название", min_length=1, max_length=MAX_KEY, examples=["счётчик"])
    action: str = choice_field("Что сделать", _ACTIONS, "set")
    value: str = template_field(
        "Значение (или сколько прибавить)", default="", max_length=MAX_VALUE
    )

    @field_validator("key")
    @classmethod
    def _named(cls, value: str) -> str:
        return _key(value)

    @field_validator("action")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _ACTIONS:
            raise ValueError("Выберите действие из списка")
        return value


class ValueOutput(BlockOutput):
    """Output of the value blocks."""

    value: str = Field(default="", title="Значение")
    found: bool = Field(default=True, title="Значение было запомнено")


class Remember(DataBlock[RememberSettings, ValueOutput]):
    """Remembers a value of the automation, or adds to a remembered number."""

    type: ClassVar[str] = "data.remember"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Запомнить значение"
    description: ClassVar[str] = (
        "Хранит значение между запусками: счётчик, последний ответ. «Взять значение» читает его."
    )
    Settings = RememberSettings
    Output = ValueOutput

    async def run(
        self, settings: RememberSettings, ctx: ExecutionContext
    ) -> BlockResult[ValueOutput]:
        """Store or add.

        Raises:
            FatalError: Adding not a number, or to a remembered text.
        """
        store = await ctx.values()
        if settings.action == "add":
            delta = parse_number(settings.value or "1", "Сколько прибавить")
            return BlockResult(ValueOutput(value=await store.add(settings.key, delta)))
        return BlockResult(ValueOutput(value=await store.set(settings.key, settings.value)))


class RecallSettings(DataSettings):
    """Settings of ``data.recall``."""

    key: str = template_field("Название", min_length=1, max_length=MAX_KEY, examples=["счётчик"])
    default: str = template_field("Если не запомнено", default="")

    @field_validator("key")
    @classmethod
    def _named(cls, value: str) -> str:
        return _key(value)


class Recall(DataBlock[RecallSettings, ValueOutput]):
    """Reads a value remembered by «Запомнить значение» (in this automation)."""

    type: ClassVar[str] = "data.recall"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Взять значение"
    description: ClassVar[str] = (
        "Читает значение, запомненное в прошлых запусках этой автоматизации."
    )
    Settings = RecallSettings
    Output = ValueOutput

    async def run(
        self, settings: RecallSettings, ctx: ExecutionContext
    ) -> BlockResult[ValueOutput]:
        """Read."""
        value = await (await ctx.values()).get(settings.key)
        if value is None:
            return BlockResult(ValueOutput(value=settings.default, found=False))
        return BlockResult(ValueOutput(value=value))
