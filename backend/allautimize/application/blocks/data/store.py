"""Store by key (TZ-controls, этап 3): lists, «already seen» marks and records between runs.

- ``store.list`` «Список»: add / remove / read / clear strings of a list (client ids, wallets);
- ``store.contains`` «Есть в списке?»: ports «Есть» / «Нет»;
- ``store.seen`` «Уже было?»: the first time a value goes on through «Новое», then through
  «Уже было» (until its mark is out) — an alert is not repeated;
- ``store.object`` «Запись»: save / read / delete a record with fields (the state of a request).

A key belongs to its automation and may hold a template (``approval:{{ n1.reply_to.message_id }}``).
A change is atomic under a lock of the row (``ValuesStore.update_data``). Test runs write too, as
«Запомнить значение». Keys of «Запомнить / Взять значение» are the same names, other data: one
name — one kind of block.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    Port,
    choice_field,
    template_field,
)
from allautimize.application.blocks.data.base import DataBlock, DataSettings
from allautimize.application.blocks.data.memory import MAX_KEY
from allautimize.application.blocks.values import TextValue, as_text, list_template_field
from allautimize.core.models.base import BaseModel

__all__ = [
    "StoreList",
    "StoreContains",
    "StoreSeen",
    "StoreObject",
    "MAX_ITEMS",
    "MAX_DATA_BYTES",
]

#: int: Most strings in a list (and «already seen» marks of a key).
MAX_ITEMS = 5000
#: int: Longest string of a list.
MAX_ITEM = 500
#: int: Biggest data of a key, bytes of JSON.
MAX_DATA_BYTES = 64 * 1024
#: int: Longest life of a key or a mark, hours (a year).
MAX_TTL_HOURS = 24 * 365
#: int: Most fields of a record set at once.
MAX_FIELDS = 20
_LIST_ACTIONS = {
    "add": "добавить (без повторов)",
    "remove": "убрать",
    "get": "прочитать",
    "clear": "очистить",
}
_OBJECT_ACTIONS = {"save": "сохранить поля", "get": "прочитать", "delete": "удалить"}
YES_PORT, NO_PORT = "yes", "no"
NEW_PORT, SEEN_PORT = "new", "seen"


def _key(value: str) -> str:
    key = value.strip()
    if not key:
        raise ValueError("Укажите название")
    if len(key) > MAX_KEY:
        raise ValueError(f"Название длиннее {MAX_KEY} символов")
    return key


def _texts(value: Any) -> list[str]:
    """Strings of a value: one value, a list (of a template), or lines of a text."""
    if value is None:
        return []
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = value.splitlines()
    else:
        items = [value]
    texts: list[str] = []
    for item in items:
        if isinstance(item, (dict, list)):
            raise FatalError("В списке хранятся строки: укажите поле, например {{ n2.field_1 }}")
        text = as_text(item).strip()
        if len(text) > MAX_ITEM:
            raise FatalError(f"Значение длиннее {MAX_ITEM} символов")
        if text and text not in texts:
            texts.append(text)
    return texts


def _ttl(hours: int) -> timedelta | None:
    return timedelta(hours=hours) if hours else None


def _fits(data: Any) -> Any:
    """The data, if it fits :data:`MAX_DATA_BYTES`.

    Raises:
        FatalError: Too big.
    """
    if len(json.dumps(data, ensure_ascii=False, default=str).encode()) > MAX_DATA_BYTES:
        raise FatalError("Хранилище переполнено: не больше 64 КБ на название")
    return data


def _ttl_field() -> Any:
    return Field(
        default=0,
        ge=0,
        le=MAX_TTL_HOURS,
        title="Хранить, часов (0 — бессрочно)",
        description="Срок отсчитывается от последнего изменения",
    )


def _key_field() -> Any:
    return template_field(
        "Название",
        min_length=1,
        max_length=300,
        examples=["клиенты", "заявка:{{ n1.message.reply_to.message_id }}"],
        description="Своё в каждой автоматизации; можно с шаблоном",
    )


# ── «Список» ──


class StoreListSettings(DataSettings):
    """Settings of ``store.list``."""

    key: str = _key_field()
    action: str = choice_field("Что сделать", _LIST_ACTIONS, "add")
    values: Any = list_template_field(
        "Значения (для «добавить» и «убрать»)",
        default="",
        examples=["{{ n2.field_1 }}", "{{ n3.items }}"],
        description="Одно значение, список или строки текста",
    )
    ttl_hours: int = _ttl_field()

    @field_validator("key")
    @classmethod
    def _named(cls, value: str) -> str:
        return _key(value)

    @field_validator("action")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _LIST_ACTIONS:
            raise ValueError("Выберите действие из списка")
        return value


class StoreListOutput(BlockOutput):
    """Output of ``store.list``."""

    items: list[str] = Field(default_factory=list, title="Список", description="После действия")
    count: int = Field(default=0, title="Сколько в списке")
    added: int = Field(default=0, title="Сколько добавлено")
    removed: int = Field(default=0, title="Сколько убрано")
    text: str = Field(default="", title="Список текстом", description="По строке на значение")


class StoreList(DataBlock[StoreListSettings, StoreListOutput]):
    """A list of strings between runs: client ids, wallets, directions."""

    type: ClassVar[str] = "store.list"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"ttl_hours"})
    title: ClassVar[str] = "Список"
    description: ClassVar[str] = (
        "Хранит список между запусками: добавить без повторов, убрать, прочитать, очистить — "
        "например, ID клиентов из команды /add."
    )
    Settings = StoreListSettings
    Output = StoreListOutput

    async def run(
        self, settings: StoreListSettings, ctx: ExecutionContext
    ) -> BlockResult[StoreListOutput]:
        """Change or read the list.

        Raises:
            FatalError: Not strings, too long, the list is too big.
        """
        store = await ctx.values()
        if settings.action == "get":
            items = _stored_list(await store.get_data(settings.key))
            return BlockResult(_list_output(items))
        if settings.action == "clear":
            items = _stored_list(await store.get_data(settings.key))
            await store.delete(settings.key)
            return BlockResult(_list_output([], removed=len(items)))
        values = _texts(settings.values)
        counts = {"added": 0, "removed": 0}

        def change(old: Any) -> list[str]:
            items = _stored_list(old)
            if settings.action == "add":
                new = [v for v in values if v not in items]
                counts["added"] = len(new)
                items = items + new
                if len(items) > MAX_ITEMS:
                    raise FatalError(f"В списке не больше {MAX_ITEMS} значений")
            else:
                kept = [v for v in items if v not in values]
                counts["removed"] = len(items) - len(kept)
                items = kept
            return list(_fits(items))

        items = await store.update_data(settings.key, change, _ttl(settings.ttl_hours))
        return BlockResult(_list_output(items, **counts))


def _stored_list(data: Any) -> list[str]:
    return [str(v) for v in data] if isinstance(data, list) else []


def _list_output(items: list[str], added: int = 0, removed: int = 0) -> StoreListOutput:
    return StoreListOutput(
        items=items, count=len(items), added=added, removed=removed, text="\n".join(items)
    )


# ── «Есть в списке?» ──


class StoreContainsSettings(DataSettings):
    """Settings of ``store.contains``."""

    key: str = _key_field()
    value: str = template_field("Что ищем", min_length=1, examples=["{{ n2.field_1 }}"])
    case_sensitive: bool = Field(default=True, title="Учитывать регистр")

    @field_validator("key")
    @classmethod
    def _named(cls, value: str) -> str:
        return _key(value)


class StoreContainsOutput(BlockOutput):
    """Output of ``store.contains``."""

    found: bool = Field(title="Есть в списке")
    count: int = Field(default=0, title="Сколько в списке")


class StoreContains(DataBlock[StoreContainsSettings, StoreContainsOutput]):
    """Whether a value is in a list of «Список»."""

    type: ClassVar[str] = "store.contains"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"case_sensitive"})
    title: ClassVar[str] = "Есть в списке?"
    description: ClassVar[str] = (
        "Проверяет, есть ли значение в списке блока «Список» этой автоматизации. "
        "Выходы «Есть» и «Нет»."
    )
    ports: ClassVar[tuple[Port, ...]] = (Port(YES_PORT, "Есть"), Port(NO_PORT, "Нет"))
    Settings = StoreContainsSettings
    Output = StoreContainsOutput

    async def run(
        self, settings: StoreContainsSettings, ctx: ExecutionContext
    ) -> BlockResult[StoreContainsOutput]:
        """Look the value up."""
        items = _stored_list(await (await ctx.values()).get_data(settings.key))
        value = settings.value.strip()
        if settings.case_sensitive:
            found = value in items
        else:
            found = value.casefold() in {v.casefold() for v in items}
        return BlockResult(
            StoreContainsOutput(found=found, count=len(items)), YES_PORT if found else NO_PORT
        )


# ── «Уже было?» ──


class StoreSeenSettings(DataSettings):
    """Settings of ``store.seen``."""

    key: str = _key_field()
    value: str = template_field(
        "Что отмечаем",
        min_length=1,
        examples=["{{ n2.items.0.hash }}", "{{ item.address }}:{{ n3.status }}"],
        description="Например, хэш перевода или «кошелёк + состояние»",
    )
    ttl_hours: int = Field(
        default=24,
        ge=0,
        le=MAX_TTL_HOURS,
        title="Помнить, часов (0 — всегда)",
        description="Через этот срок значение снова будет «Новым»",
    )

    @field_validator("key")
    @classmethod
    def _named(cls, value: str) -> str:
        return _key(value)


class StoreSeenOutput(BlockOutput):
    """Output of ``store.seen``."""

    is_new: bool = Field(title="Новое значение")
    count: int = Field(default=0, title="Сколько отметок помнит")


class StoreSeen(DataBlock[StoreSeenSettings, StoreSeenOutput]):
    """The first time «Новое», then «Уже было»: an alert or a reaction is not repeated."""

    type: ClassVar[str] = "store.seen"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"ttl_hours"})
    title: ClassVar[str] = "Уже было?"
    description: ClassVar[str] = (
        "Первый раз значение идёт по выходу «Новое» и запоминается, дальше — «Уже было» "
        "(пока не выйдет срок). Чтобы не повторять алерт по тому же кошельку или переводу."
    )
    ports: ClassVar[tuple[Port, ...]] = (Port(NEW_PORT, "Новое"), Port(SEEN_PORT, "Уже было"))
    Settings = StoreSeenSettings
    Output = StoreSeenOutput

    async def run(
        self, settings: StoreSeenSettings, ctx: ExecutionContext
    ) -> BlockResult[StoreSeenOutput]:
        """Check and mark the value at once (two runs with one value: one is «Новое»).

        Raises:
            FatalError: Too many marks.
        """
        value = settings.value.strip()
        if len(value) > MAX_ITEM:
            raise FatalError(f"Значение длиннее {MAX_ITEM} символов")
        now = datetime.now(UTC).timestamp()
        until = now + settings.ttl_hours * 3600 if settings.ttl_hours else None
        state = {"new": False}

        def change(old: Any) -> dict[str, float | None]:
            marks = {
                k: v
                for k, v in (old.items() if isinstance(old, dict) else [])
                if v is None or (isinstance(v, (int, float)) and v > now)
            }
            state["new"] = value not in marks
            if state["new"]:
                marks[value] = until
                if len(marks) > MAX_ITEMS:  # the oldest marks go first
                    marks = dict(list(marks.items())[-MAX_ITEMS:])
            return dict(_fits(marks))

        # The key lives as long as its longest mark; marks «forever» keep it forever.
        marks = await (await ctx.values()).update_data(
            settings.key, change, _ttl(settings.ttl_hours)
        )
        port = NEW_PORT if state["new"] else SEEN_PORT
        return BlockResult(StoreSeenOutput(is_new=state["new"], count=len(marks)), port)


# ── «Запись» ──


class RecordField(BaseModel):
    """A field of a record: name and value (a template keeps numbers and lists)."""

    name: str = Field(
        min_length=1,
        max_length=60,
        pattern=r"^[A-Za-z0-9_-]+$",
        title="Поле (латиницей)",
        examples=["status"],
        description="Латиница, цифры, _ и -: так поле видно в шаблонах {{ n3.data.status }}",
    )
    value: TextValue = template_field("Значение", default="", examples=["{{ n1.message.from.id }}"])


class StoreObjectSettings(DataSettings):
    """Settings of ``store.object``."""

    key: str = _key_field()
    action: str = choice_field("Что сделать", _OBJECT_ACTIONS, "save")
    fields: list[RecordField] = Field(
        default_factory=list,
        max_length=MAX_FIELDS,
        title="Поля (для «сохранить»)",
        description="Меняются только эти поля, остальные остаются",
    )
    ttl_hours: int = _ttl_field()

    @field_validator("key")
    @classmethod
    def _named(cls, value: str) -> str:
        return _key(value)

    @field_validator("action")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _OBJECT_ACTIONS:
            raise ValueError("Выберите действие из списка")
        return value


class StoreObjectOutput(BlockOutput):
    """Output of ``store.object``."""

    data: dict[str, Any] = Field(default_factory=dict, title="Поля записи")
    found: bool = Field(default=False, title="Запись была")


class StoreObject(DataBlock[StoreObjectSettings, StoreObjectOutput]):
    """A record with fields between runs: the state of a request, who confirmed, the time."""

    type: ClassVar[str] = "store.object"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"ttl_hours"})
    title: ClassVar[str] = "Запись"
    description: ClassVar[str] = (
        "Хранит запись с полями между запусками: сохранить поля, прочитать, удалить — "
        "например, состояние заявки по ID сообщения."
    )
    Settings = StoreObjectSettings
    Output = StoreObjectOutput

    async def run(
        self, settings: StoreObjectSettings, ctx: ExecutionContext
    ) -> BlockResult[StoreObjectOutput]:
        """Save the fields (others stay), read or delete the record.

        Raises:
            FatalError: No fields to save, the record is too big.
        """
        store = await ctx.values()
        if settings.action == "get":
            data = await store.get_data(settings.key)
            found = isinstance(data, dict)
            return BlockResult(StoreObjectOutput(data=data if found else {}, found=found))
        if settings.action == "delete":
            data = await store.get_data(settings.key)
            await store.delete(settings.key)
            return BlockResult(StoreObjectOutput(found=isinstance(data, dict)))
        if not settings.fields:
            raise FatalError("Укажите поля, которые сохранить")
        state = {"found": False}

        def change(old: Any) -> dict[str, Any]:
            state["found"] = isinstance(old, dict)
            record = dict(old) if isinstance(old, dict) else {}
            record.update({f.name: f.value for f in settings.fields})
            return dict(_fits(record))

        data = await store.update_data(settings.key, change, _ttl(settings.ttl_hours))
        return BlockResult(StoreObjectOutput(data=data, found=state["found"]))
