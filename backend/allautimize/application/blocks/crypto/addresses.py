"""Transform ``crypto.match_address`` («Найти адрес по хвосту», TZ-controls, этап 7).

A screenshot or a message shows an address cut in the middle — «TQ8b…x9Kd» — or only its end;
the block finds the full address in a list (a sheet of wallets). ``0x…`` addresses are compared
without case (hex), the others with case (base58, base64).
"""

import re
from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    Port,
    template_field,
)
from allautimize.application.blocks.values import (
    ListValue,
    TextValue,
    as_text,
    get_path,
    list_template_field,
)

__all__ = ["MatchAddress", "MatchAddressSettings", "MatchAddressOutput", "MIN_PART", "mask_of"]

#: int: Shortest known part of an address: fewer characters match too many.
MIN_PART = 4
#: int: Longest list searched.
MAX_ITEMS = 5000
#: re.Pattern: The cut in the middle: «…», «...», «..», «*».
_CUT = re.compile(r"…|\.{2,}|\*+")
FOUND_PORT, MANY_PORT, NOT_FOUND_PORT = "found", "many", "not_found"


def mask_of(value: str) -> tuple[str, str]:
    """Start and end of an address from its cut form; no cut — the end only.

    Raises:
        FatalError: Less than :data:`MIN_PART` known characters, or several cuts.
    """
    text = re.sub(r"\s+", "", value)
    parts = _CUT.split(text)
    if len(parts) > 2:
        raise FatalError("В адресе несколько пропусков: оставьте один «…» в середине")
    start, end = (parts[0], parts[1]) if len(parts) == 2 else ("", parts[0])
    if len(start) + len(end) < MIN_PART:
        raise FatalError(f"Известно меньше {MIN_PART} символов адреса — совпадений будет много")
    return start, end


def _fits(address: str, start: str, end: str, whole: bool) -> bool:
    """The address has the start and the end (or is the typed one, if no cut)."""
    if address.lower().startswith("0x"):
        address, start, end = address.lower(), start.lower(), end.lower()
    if whole and address == end:
        return True
    return (
        len(address) >= len(start) + len(end)
        and address.startswith(start)
        and address.endswith(end)
    )


class MatchAddressSettings(BlockSettings):
    """Settings of ``crypto.match_address``."""

    value: TextValue = template_field(
        "Адрес или его часть",
        examples=["TQ8b…x9Kd", "…x9Kd", "{{ n2.fields.wallet }}"],
        description="Начало и конец через «…», «...» или «*»; без пропуска — конец адреса",
    )
    items: ListValue = list_template_field(
        "Где искать", examples=["{{ n3.rows }}"], description="Адреса или строки таблицы"
    )
    field: str = Field(
        default="",
        max_length=200,
        title="Столбец с адресом",
        examples=["Кошелёк"],
        description="Пусто — элементы списка сами адреса",
    )


class MatchAddressOutput(BlockOutput):
    """Output of ``crypto.match_address``."""

    found: bool = Field(title="Найден ровно один")
    address: str = Field(default="", title="Полный адрес (если один)")
    # Any: the element of the list as it came (a row of a sheet).
    item: Any = Field(default=None, title="Элемент (если один)")
    position: int = Field(default=0, title="Место в списке (с 1, 0 — нет)")
    matches: list[Any] = Field(default_factory=list, title="Все подходящие элементы")
    count: int = Field(default=0, title="Сколько подошло")


class MatchAddress(Block[MatchAddressSettings, MatchAddressOutput]):
    """Finds the full address in a list by its start and end."""

    type: ClassVar[str] = "crypto.match_address"
    version: ClassVar[int] = 1
    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    title: ClassVar[str] = "Найти адрес по хвосту"
    description: ClassVar[str] = (
        "Находит полный адрес кошелька в списке по началу и концу («TQ8b…x9Kd») или по концу: "
        "адрес со скриншота — строка таблицы."
    )
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Найден один"),
        Port(MANY_PORT, "Подходят несколько"),
        Port(NOT_FOUND_PORT, "Не найден"),
    )
    timeout: ClassVar[float] = 10.0
    Settings = MatchAddressSettings
    Output = MatchAddressOutput
    history_fields: ClassVar[frozenset[str]] = frozenset()

    async def run(
        self, settings: MatchAddressSettings, ctx: ExecutionContext
    ) -> BlockResult[MatchAddressOutput]:
        """Compare every element.

        Raises:
            FatalError: Too few known characters, the list is too long, or a row has no such
                column.
        """
        if len(settings.items) > MAX_ITEMS:
            raise FatalError(f"Слишком длинный список: {len(settings.items)} > {MAX_ITEMS}")
        start, end = mask_of(as_text(settings.value))
        whole = not start and not _CUT.search(as_text(settings.value))
        matches: list[tuple[int, Any, str]] = []
        for index, item in enumerate(settings.items, start=1):
            try:
                address = as_text(get_path(item, settings.field)).strip()
            except FatalError as error:
                raise FatalError(f"Элемент {index}: {error.message}") from error
            if address and _fits(address, start, end, whole):
                matches.append((index, item, address))
        output = MatchAddressOutput(
            found=len(matches) == 1, matches=[m[1] for m in matches], count=len(matches)
        )
        if len(matches) == 1:
            output.position, output.item, output.address = matches[0]
            return BlockResult(output, FOUND_PORT)
        return BlockResult(output, MANY_PORT if matches else NOT_FOUND_PORT)
