"""Pure conditions: decide by their settings only, without services or the network.

Such a condition can be checked before a run is created (``executor/trigger_gate.py``): if every
path from the trigger ends in an output without connections, the run is not created at all.
"""

import re
from abc import abstractmethod
from typing import Any, ClassVar, Generic

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    OutputT,
    Port,
    SettingsT,
)

__all__ = [
    "PureCondition",
    "ConditionOutput",
    "YES_NO_PORTS",
    "parse_number",
    "parse_bool",
    "yes_no",
]

#: tuple[Port, ...]: Outputs «Да» and «Нет» of every yes/no condition.
YES_NO_PORTS = (Port("true", "Да"), Port("false", "Нет"))

#: re.Pattern: Spaces inside a number: «1 200,50», thin and non-breaking spaces too.
_SPACES = re.compile(r"[\s  ]")


class ConditionOutput(BlockOutput):
    """Output of a yes/no condition."""

    matched: bool = Field(title="Условие выполнено")


class PureCondition(Block[SettingsT, OutputT], Generic[SettingsT, OutputT]):
    """Condition without side effects: its port depends only on its settings (and the clock)."""

    category: ClassVar[BlockCategory] = BlockCategory.CONDITION
    ports: ClassVar[tuple[Port, ...]] = YES_NO_PORTS
    timeout: ClassVar[float] = 5.0

    @abstractmethod
    def decide(self, settings: SettingsT) -> BlockResult[OutputT]:
        """Output and port by the settings after templates.

        Raises:
            FatalError: A value cannot be checked (not a number, etc.).
        """

    async def run(self, settings: SettingsT, ctx: ExecutionContext) -> BlockResult[OutputT]:
        """Same as :meth:`decide`: the context is not needed."""
        return self.decide(settings)


def yes_no(matched: bool) -> BlockResult[ConditionOutput]:
    """Result of a yes/no condition."""
    return BlockResult(ConditionOutput(matched=matched), "true" if matched else "false")


def parse_number(value: Any, what: str) -> float:
    """A number from data or text: «1 200,50», «-3», «12.5».

    Raises:
        FatalError: Not a number; the text names the field.
    """
    if isinstance(value, bool):
        raise FatalError(f"{what}: ожидается число, а не да/нет")
    if isinstance(value, (int, float)):
        return float(value)
    text = _SPACES.sub("", str(value or "")).replace(",", ".")
    try:
        return float(text)
    except ValueError as error:
        shown = str(value)[:40] or "пусто"
        raise FatalError(f"{what}: «{shown}» — не число") from error


#: frozenset[str]: Texts that mean «yes»; everything else non-empty is checked against «no».
_YES = frozenset({"true", "1", "да", "yes", "y", "истина", "on"})
_NO = frozenset({"false", "0", "нет", "no", "n", "ложь", "off", "", "none", "null"})


def parse_bool(value: Any) -> bool:
    """Yes/no from data: a boolean, a number or a text («да», «true», «1»…).

    Raises:
        FatalError: The text is neither yes nor no.
    """
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip().casefold()
    if text in _YES:
        return True
    if text in _NO:
        return False
    raise FatalError(f"Значение «{str(value)[:40]}» — не да/нет")
