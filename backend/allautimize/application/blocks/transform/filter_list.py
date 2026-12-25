"""Transform ``transform.filter_list``: keep the elements of a list that fit a comparison.

The comparison is with a value or with another field of the same element: rows of a sheet
whose balance is below their own limit — ``balance`` < ``row.Лимит``. For ``<``/``>`` an empty
value does not fit (a wallet the explorer could not check has no balance): it is not «below the
limit»; its error is shown by the block that made it.
"""

import json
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
    choice_field,
    template_field,
)
from allautimize.application.blocks.values import (
    NUMERIC_OPERATORS,
    OPERATORS,
    ListValue,
    TextValue,
    as_text,
    compare,
    get_path,
    list_template_field,
)

__all__ = ["FilterList", "FilterListSettings", "FilterListOutput", "MAX_ITEMS", "listed"]

#: int: Longest list a list block takes.
MAX_ITEMS = 1000
#: dict[str, str]: Comparisons of the filter: those of conditions and «in a list» (этап 4).
FILTER_OPERATORS = {
    **OPERATORS,
    "in_list": "есть в списке",
    "not_in_list": "нет в списке",
}
_LIST_OPERATORS = frozenset({"in_list", "not_in_list"})


class FilterListSettings(BlockSettings):
    """Settings of ``transform.filter_list``."""

    items: ListValue = list_template_field("Список", examples=["{{ n2.rows }}"])
    field: str = Field(
        default="",
        max_length=200,
        title="Поле элемента",
        examples=["balance", "row.Лимит"],
        description="Через точку; пусто — сам элемент",
    )
    operator: str = choice_field("Сравнение", FILTER_OPERATORS, "lt")
    value: TextValue = template_field(
        "Значение", default="", examples=["100"], description="Если не задано поле для сравнения"
    )
    value_field: str = Field(
        default="",
        max_length=200,
        title="Или сравнить с полем того же элемента",
        examples=["row.Лимит"],
        description="Задано — «Значение» не используется",
    )


class FilterListOutput(BlockOutput):
    """Output of ``transform.filter_list``."""

    items: list[Any] = Field(title="Подходящие элементы", description="{{ nX.items.0.… }}")
    count: int = Field(title="Сколько подошло")
    total: int = Field(title="Сколько было")


class FilterList(Block[FilterListSettings, FilterListOutput]):
    """Keeps the elements of a list that fit a comparison."""

    type: ClassVar[str] = "transform.filter_list"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"value_field"})
    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    title: ClassVar[str] = "Фильтр списка"
    description: ClassVar[str] = (
        "Оставляет элементы списка, у которых поле больше, меньше, равно значению "
        "или другому полю того же элемента."
    )
    timeout: ClassVar[float] = 10.0
    Settings = FilterListSettings
    Output = FilterListOutput

    async def run(
        self, settings: FilterListSettings, ctx: ExecutionContext
    ) -> BlockResult[FilterListOutput]:
        """Compare every element.

        Raises:
            FatalError: The list is too long, an element has no such field, or ``<``/``>``
                of a value that is not a number (the text names the element).
        """
        if len(settings.items) > MAX_ITEMS:
            raise FatalError(f"Слишком длинный список: {len(settings.items)} > {MAX_ITEMS}")
        kept: list[Any] = []
        for index, item in enumerate(settings.items, start=1):
            try:
                left = get_path(item, settings.field)
                right = (
                    get_path(item, settings.value_field) if settings.value_field else settings.value
                )
                if settings.operator in NUMERIC_OPERATORS and _empty(left, right):
                    continue
                if settings.operator in _LIST_OPERATORS:
                    inside = as_text(left).strip() in listed(right)
                    fits = inside == (settings.operator == "in_list")
                else:
                    fits = compare(left, settings.operator, right)
            except FatalError as error:
                raise FatalError(f"Элемент {index}: {error.message}") from error
            if fits:
                kept.append(item)
        return BlockResult(FilterListOutput(items=kept, count=len(kept), total=len(settings.items)))


def listed(value: Any) -> set[str]:
    """Texts of a list for «есть в списке»: a list of a template (as JSON text), or lines and
    commas of a text («TXyz, 0xAbc»).
    """
    if isinstance(value, list):
        items: list[Any] = value
    else:
        text = as_text(value).strip()
        try:
            parsed = json.loads(text) if text.startswith("[") else None
        except ValueError:
            parsed = None
        items = parsed if isinstance(parsed, list) else re.split(r"[\n,;]", text)
    return {as_text(item).strip() for item in items if as_text(item).strip()}


def _empty(*values: Any) -> bool:
    """One of the values is ``None`` or a blank text."""
    return any(value is None or (isinstance(value, str) and not value.strip()) for value in values)
