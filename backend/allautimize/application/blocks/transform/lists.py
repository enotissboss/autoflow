"""Operations with lists (TZ-controls, этап 4): totals, sort, find, compare, changes, repeats.

Lists come from templates (``{{ n2.rows }}``, ``{{ n3.items }}``); a field of an element is a
dotted path (``balance``, ``row.Лимит``), empty — the element itself. Pure blocks except
«Новое с прошлого запуска», which keeps the keys of the last run in the state of its node.
"""

import hashlib
from decimal import Decimal
from typing import Any, ClassVar, Generic

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    OutputT,
    Port,
    SettingsT,
    choice_field,
    template_field,
)
from allautimize.application.blocks.values import (
    OPERATORS,
    ListValue,
    TextValue,
    as_text,
    compare,
    get_path,
    list_template_field,
    parse_number,
)

__all__ = [
    "ListAggregate",
    "ListSort",
    "ListFind",
    "ListUnique",
    "ListCompare",
    "ListChanges",
    "MAX_ITEMS",
]

#: int: Longest list a list block takes (as «Фильтр списка»).
MAX_ITEMS = 1000
#: int: Most groups of «Итог по списку» and «Повторы».
MAX_GROUPS = 500
_FOUND, _NOT_FOUND = "found", "not_found"


def _field(
    title: str, examples: list[str], description: str = "Через точку; пусто — сам элемент"
) -> Any:
    return Field(
        default="", max_length=200, title=title, examples=examples, description=description
    )


def _checked(items: list[Any]) -> list[Any]:
    """The list, if not too long.

    Raises:
        FatalError: Longer than :data:`MAX_ITEMS`.
    """
    if len(items) > MAX_ITEMS:
        raise FatalError(f"Слишком длинный список: {len(items)} > {MAX_ITEMS}")
    return items


def _value(item: Any, path: str, index: int) -> Any:
    """Field of an element; the error names the element.

    Raises:
        FatalError: No such field.
    """
    try:
        return get_path(item, path)
    except FatalError as error:
        raise FatalError(f"Элемент {index}: {error.message}") from error


def _key(value: Any) -> str:
    """A value as a key of a group or a comparison: text without spaces at the ends."""
    return as_text(value).strip()


def _number(value: Decimal) -> float:
    return float(value)


class _ListBlock(Block[SettingsT, OutputT], Generic[SettingsT, OutputT]):
    """A block of lists: instant, no services."""

    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    timeout: ClassVar[float] = 10.0


# ── «Итог по списку» ──


class ListAggregateSettings(BlockSettings):
    """Settings of ``list.aggregate``."""

    items: ListValue = list_template_field("Список", examples=["{{ n3.items }}"])
    field: str = _field("Поле с числом", ["balance", "row.Сумма"])
    group_by: str = _field(
        "Группировать по полю (необязательно)", ["network", "row.Контур"], "Пусто — один итог"
    )


class ListGroupTotal(BlockOutput):
    """Totals of one group."""

    group: str = Field(default="", title="Группа")
    sum: float = Field(default=0.0, title="Сумма")
    min: float | None = Field(default=None, title="Минимум")
    max: float | None = Field(default=None, title="Максимум")
    avg: float | None = Field(default=None, title="Среднее")
    count: int = Field(default=0, title="Сколько чисел")


class ListAggregateOutput(ListGroupTotal):
    """Output of ``list.aggregate``: totals of the whole list and of each group."""

    total: int = Field(default=0, title="Сколько элементов")
    skipped: int = Field(default=0, title="Сколько не числа (пропущены)")
    groups: list[ListGroupTotal] = Field(default_factory=list, title="По группам")


def _totals(numbers: list[Decimal], group: str = "") -> ListGroupTotal:
    if not numbers:
        return ListGroupTotal(group=group)
    total = sum(numbers, Decimal(0))
    return ListGroupTotal(
        group=group,
        sum=_number(total),
        min=_number(min(numbers)),
        max=_number(max(numbers)),
        avg=_number(total / len(numbers)),
        count=len(numbers),
    )


class ListAggregate(_ListBlock[ListAggregateSettings, ListAggregateOutput]):
    """Sum, minimum, maximum, average and count of a field, also by groups."""

    type: ClassVar[str] = "list.aggregate"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Итог по списку"
    description: ClassVar[str] = (
        "Сумма, минимум, максимум, среднее и количество по полю списка; можно по группам — "
        "например, баланс по сетям или контурам."
    )
    Settings = ListAggregateSettings
    Output = ListAggregateOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"groups[].group"})

    async def run(
        self, settings: ListAggregateSettings, ctx: ExecutionContext
    ) -> BlockResult[ListAggregateOutput]:
        """Count the totals; values that are not numbers are skipped and counted.

        Raises:
            FatalError: The list is too long, an element has no such field, too many groups.
        """
        items = _checked(settings.items)
        numbers: list[Decimal] = []
        groups: dict[str, list[Decimal]] = {}
        skipped = 0
        for index, item in enumerate(items, start=1):
            number = parse_number(_value(item, settings.field, index))
            if number is None:
                skipped += 1
                continue
            numbers.append(number)
            if settings.group_by.strip():
                group = _key(_value(item, settings.group_by, index))
                groups.setdefault(group, []).append(number)
                if len(groups) > MAX_GROUPS:
                    raise FatalError(f"Слишком много групп: больше {MAX_GROUPS}")
        whole = _totals(numbers)
        return BlockResult(
            ListAggregateOutput(
                **whole.model_dump(),
                total=len(items),
                skipped=skipped,
                groups=[_totals(values, name) for name, values in groups.items()],
            )
        )


# ── «Сортировать список» ──

_SORT_ORDERS = {"asc": "по возрастанию", "desc": "по убыванию"}
_SORT_AS = {"number": "как числа", "text": "как текст"}


class ListSortSettings(BlockSettings):
    """Settings of ``list.sort``."""

    items: ListValue = list_template_field("Список", examples=["{{ n2.rows }}"])
    field: str = _field("По какому полю", ["rate", "row.Дата"])
    order: str = choice_field("Порядок", _SORT_ORDERS, "asc")
    compare_as: str = choice_field("Сравнивать", _SORT_AS, "number")

    @field_validator("order")
    @classmethod
    def _order(cls, value: str) -> str:
        if value not in _SORT_ORDERS:
            raise ValueError("Выберите порядок из списка")
        return value

    @field_validator("compare_as")
    @classmethod
    def _as(cls, value: str) -> str:
        if value not in _SORT_AS:
            raise ValueError("Выберите, как сравнивать")
        return value


class ListItemsOutput(BlockOutput):
    """A list and its length."""

    items: list[Any] = Field(default_factory=list, title="Список", description="{{ nX.items.0.… }}")
    count: int = Field(default=0, title="Сколько элементов")


class ListSort(_ListBlock[ListSortSettings, ListItemsOutput]):
    """Sorts a list by a field: numbers or texts, up or down."""

    type: ClassVar[str] = "list.sort"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"compare_as"})
    title: ClassVar[str] = "Сортировать список"
    description: ClassVar[str] = (
        "Сортирует список по полю — числа или текст, по возрастанию или убыванию. "
        "Элементы без числа — в конце."
    )
    Settings = ListSortSettings
    Output = ListItemsOutput

    async def run(
        self, settings: ListSortSettings, ctx: ExecutionContext
    ) -> BlockResult[ListItemsOutput]:
        """Sort; the order of equal elements stays.

        Raises:
            FatalError: The list is too long, an element has no such field.
        """
        items = _checked(settings.items)
        keyed = [(_value(item, settings.field, i), item) for i, item in enumerate(items, 1)]
        reverse = settings.order == "desc"
        if settings.compare_as == "number":
            with_number = [(parse_number(v), item) for v, item in keyed]
            numbers = [(n, item) for n, item in with_number if n is not None]
            rest = [item for n, item in with_number if n is None]
            numbers.sort(key=lambda pair: pair[0], reverse=reverse)
            result = [item for _, item in numbers] + rest
        else:
            result = [
                item
                for _, item in sorted(
                    keyed, key=lambda pair: _key(pair[0]).casefold(), reverse=reverse
                )
            ]
        return BlockResult(ListItemsOutput(items=result, count=len(result)))


# ── «Найти в списке» ──


class ListFindSettings(BlockSettings):
    """Settings of ``list.find``."""

    items: ListValue = list_template_field("Список", examples=["{{ n3.items }}"])
    field: str = _field("Поле элемента", ["name", "row.Кошелёк"])
    operator: str = choice_field("Сравнение", OPERATORS, "eq")
    value: TextValue = template_field("Значение", default="", examples=["Atom-Exchange"])

    @field_validator("operator")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in OPERATORS:
            raise ValueError("Выберите сравнение из списка")
        return value


class ListFindOutput(BlockOutput):
    """Output of ``list.find``."""

    item: Any = Field(default=None, title="Найденный элемент", description="{{ nX.item.… }}")
    position: int = Field(default=0, title="Место в списке (с 1, 0 — нет)")
    positions: list[int] = Field(default_factory=list, title="Все подходящие места")
    count: int = Field(default=0, title="Сколько подошло")
    total: int = Field(default=0, title="Сколько элементов")


class ListFind(_ListBlock[ListFindSettings, ListFindOutput]):
    """The first element that fits, and its place in the list."""

    type: ClassVar[str] = "list.find"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Найти в списке"
    description: ClassVar[str] = (
        "Находит первый элемент, у которого поле равно (больше, содержит…) значению, и его "
        "место в списке — например, место своего сайта в выдаче. Выходы «Найден» и «Нет»."
    )
    ports: ClassVar[tuple[Port, ...]] = (Port(_FOUND, "Найден"), Port(_NOT_FOUND, "Нет"))
    Settings = ListFindSettings
    Output = ListFindOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"positions"})

    async def run(
        self, settings: ListFindSettings, ctx: ExecutionContext
    ) -> BlockResult[ListFindOutput]:
        """Compare every element; elements whose field is not a number skip ``<``/``>``.

        Raises:
            FatalError: The list is too long, an element has no such field.
        """
        items = _checked(settings.items)
        positions: list[int] = []
        for index, item in enumerate(items, start=1):
            left = _value(item, settings.field, index)
            try:
                fits = compare(left, settings.operator, settings.value)
            except FatalError:
                fits = False  # «<» of a text: this element does not fit
            if fits:
                positions.append(index)
        if not positions:
            return BlockResult(ListFindOutput(total=len(items)), _NOT_FOUND)
        first = positions[0]
        return BlockResult(
            ListFindOutput(
                item=items[first - 1],
                position=first,
                positions=positions,
                count=len(positions),
                total=len(items),
            ),
            _FOUND,
        )


# ── «Без повторов / сколько раз» ──


class ListUniqueSettings(BlockSettings):
    """Settings of ``list.unique``."""

    items: ListValue = list_template_field("Список", examples=["{{ n2.items }}"])
    field: str = _field("По какому полю считать повторы", ["email", "row.Кошелёк"])
    min_count: int = Field(
        default=2,
        ge=2,
        le=MAX_ITEMS,
        title="Повтор — это сколько раз и больше",
        description="Для списка «Повторы»",
    )


class ListGroupCount(BlockOutput):
    """A value and how many times it is in the list."""

    value: str = Field(default="", title="Значение")
    count: int = Field(default=0, title="Сколько раз")


class ListUniqueOutput(BlockOutput):
    """Output of ``list.unique``."""

    items: list[Any] = Field(default_factory=list, title="Без повторов (первые)")
    count: int = Field(default=0, title="Сколько без повторов")
    repeated: list[ListGroupCount] = Field(
        default_factory=list, title="Повторы", description="Значения, которые встречаются чаще"
    )
    repeated_count: int = Field(default=0, title="Сколько значений повторяется")
    total: int = Field(default=0, title="Сколько было")


class ListUnique(_ListBlock[ListUniqueSettings, ListUniqueOutput]):
    """A list without repeats by a field, and the values that repeat N times and more."""

    type: ClassVar[str] = "list.unique"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"min_count"})
    title: ClassVar[str] = "Без повторов"
    description: ClassVar[str] = (
        "Убирает повторы по полю (остаётся первый) и показывает, какие значения встречаются "
        "N раз и больше — например, «выводит 3 и более раз»."
    )
    Settings = ListUniqueSettings
    Output = ListUniqueOutput

    async def run(
        self, settings: ListUniqueSettings, ctx: ExecutionContext
    ) -> BlockResult[ListUniqueOutput]:
        """Group by the field.

        Raises:
            FatalError: The list is too long, an element has no such field.
        """
        items = _checked(settings.items)
        first: dict[str, Any] = {}
        counts: dict[str, int] = {}
        for index, item in enumerate(items, start=1):
            key = _key(_value(item, settings.field, index))
            first.setdefault(key, item)
            counts[key] = counts.get(key, 0) + 1
        repeated = sorted(
            (
                ListGroupCount(value=k, count=c)
                for k, c in counts.items()
                if c >= settings.min_count
            ),
            key=lambda group: -group.count,
        )[:MAX_GROUPS]
        unique = list(first.values())
        return BlockResult(
            ListUniqueOutput(
                items=unique,
                count=len(unique),
                repeated=repeated,
                repeated_count=len(repeated),
                total=len(items),
            )
        )


# ── «Сравнить списки» ──


class ListCompareSettings(BlockSettings):
    """Settings of ``list.compare``."""

    first: ListValue = list_template_field("Первый список", examples=["{{ n2.rows }}"])
    first_field: str = _field("Ключ в первом", ["row.Кошелёк"])
    second: ListValue = list_template_field("Второй список", examples=["{{ n3.items }}"])
    second_field: str = _field("Ключ во втором", ["address"])
    case_sensitive: bool = Field(default=True, title="Учитывать регистр")


class ListCompareOutput(BlockOutput):
    """Output of ``list.compare``."""

    only_first: list[Any] = Field(default_factory=list, title="Только в первом")
    only_second: list[Any] = Field(default_factory=list, title="Только во втором")
    both: list[Any] = Field(default_factory=list, title="В обоих (из первого)")
    only_first_count: int = Field(default=0, title="Сколько только в первом")
    only_second_count: int = Field(default=0, title="Сколько только во втором")
    both_count: int = Field(default=0, title="Сколько в обоих")


class ListCompare(_ListBlock[ListCompareSettings, ListCompareOutput]):
    """Two lists by a key: what is only in the first, only in the second, in both."""

    type: ClassVar[str] = "list.compare"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"case_sensitive"})
    title: ClassVar[str] = "Сравнить списки"
    description: ClassVar[str] = (
        "Сравнивает два списка по ключу: что есть только в первом, только во втором и в обоих — "
        "например, кошельки таблицы и кошельки из переводов."
    )
    Settings = ListCompareSettings
    Output = ListCompareOutput

    async def run(
        self, settings: ListCompareSettings, ctx: ExecutionContext
    ) -> BlockResult[ListCompareOutput]:
        """Compare by the keys.

        Raises:
            FatalError: A list is too long, an element has no such field.
        """
        first, second = _checked(settings.first), _checked(settings.second)

        def key(item: Any, path: str, index: int) -> str:
            text = _key(_value(item, path, index))
            return text if settings.case_sensitive else text.casefold()

        first_keys = [key(item, settings.first_field, i) for i, item in enumerate(first, 1)]
        second_keys = [key(item, settings.second_field, i) for i, item in enumerate(second, 1)]
        in_first, in_second = set(first_keys), set(second_keys)
        only_first = [item for item, k in zip(first, first_keys) if k not in in_second]
        both = [item for item, k in zip(first, first_keys) if k in in_second]
        only_second = [item for item, k in zip(second, second_keys) if k not in in_first]
        return BlockResult(
            ListCompareOutput(
                only_first=only_first,
                only_second=only_second,
                both=both,
                only_first_count=len(only_first),
                only_second_count=len(only_second),
                both_count=len(both),
            )
        )


# ── «Новое с прошлого запуска» ──

_FIRST_RUN = {"nothing": "ничего не считать новым", "all": "считать новым всё"}


class ListChangesSettings(BlockSettings):
    """Settings of ``list.changes``."""

    items: ListValue = list_template_field("Список", examples=["{{ n2.rows }}"])
    key_field: str = _field(
        "Ключ элемента", ["row.Кошелёк", "id"], "Через точку; пусто — сам элемент"
    )
    watch_field: str = Field(
        default="",
        max_length=200,
        title="Следить за полем (необязательно)",
        examples=["row.Статус", "balance"],
        description="Изменилось — элемент в «Изменились»; пусто — только новые и пропавшие",
    )
    first_run: str = choice_field("Первый запуск", _FIRST_RUN, "nothing")

    @field_validator("first_run")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _FIRST_RUN:
            raise ValueError("Выберите вариант из списка")
        return value


class ListChangesOutput(BlockOutput):
    """Output of ``list.changes``."""

    new: list[Any] = Field(default_factory=list, title="Новые")
    changed: list[Any] = Field(default_factory=list, title="Изменились")
    gone: list[str] = Field(default_factory=list, title="Пропали (ключи)")
    new_count: int = Field(default=0, title="Сколько новых")
    changed_count: int = Field(default=0, title="Сколько изменилось")
    gone_count: int = Field(default=0, title="Сколько пропало")
    first_run: bool = Field(default=False, title="Первый запуск (сравнивать не с чем)")


def _fingerprint(value: Any) -> str:
    """A short hash of a watched value: the state keeps no data, only whether it changed."""
    return hashlib.sha256(as_text(value).strip().encode()).hexdigest()[:16]


class ListChanges(_ListBlock[ListChangesSettings, ListChangesOutput]):
    """New, changed and gone elements of a list since the last run of the automation."""

    type: ClassVar[str] = "list.changes"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"watch_field", "first_run"})
    title: ClassVar[str] = "Новое с прошлого запуска"
    description: ClassVar[str] = (
        "Сравнивает список с прошлым запуском: новые элементы, пропавшие и те, у которых "
        "изменилось поле — например, новые строки таблицы или новые уволенные."
    )
    Settings = ListChangesSettings
    Output = ListChangesOutput

    async def run(
        self, settings: ListChangesSettings, ctx: ExecutionContext
    ) -> BlockResult[ListChangesOutput]:
        """Compare with the keys of the last run; save the keys of this one.

        The state keeps the keys and a hash of the watched field, not the elements. It is saved
        after a successful run; a test run compares and saves nothing.

        Raises:
            FatalError: The list is too long, an element has no such field.
        """
        items = _checked(settings.items)
        current: dict[str, str] = {}
        by_key: dict[str, Any] = {}
        for index, item in enumerate(items, start=1):
            key = _key(_value(item, settings.key_field, index))
            watched = _value(item, settings.watch_field, index) if settings.watch_field else ""
            current.setdefault(key, _fingerprint(watched))
            by_key.setdefault(key, item)
        state = await ctx.load_state()
        ctx.save_state({"keys": current})
        if state is None:
            new = list(by_key.values()) if settings.first_run == "all" else []
            return BlockResult(ListChangesOutput(new=new, new_count=len(new), first_run=True))
        previous: dict[str, str] = state.get("keys", {})
        new = [item for key, item in by_key.items() if key not in previous]
        changed = [
            item
            for key, item in by_key.items()
            if settings.watch_field and key in previous and previous[key] != current[key]
        ]
        gone = [key for key in previous if key not in current]
        return BlockResult(
            ListChangesOutput(
                new=new,
                changed=changed,
                gone=gone,
                new_count=len(new),
                changed_count=len(changed),
                gone_count=len(gone),
            )
        )
