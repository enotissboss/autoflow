"""«Пачка: положить» and «Пачка: забрать» (TZ-aurora, этап 9): many events → one message.

A bot of a platform sends seven «camera is down» messages in five minutes; a notice per message is
noise. The run of every message puts its item into the batch; the first run of a new batch goes by
«Первый», waits («Пауза») and takes the whole batch; the others go by «Добавлено» and end there.

Both steps are atomic (``ValuesStore.update_data``): an item that comes while the batch is taken
starts the next batch, nothing is lost or taken twice. A batch whose first run failed and did not
take it is taken over after its window and :data:`TAKEOVER_GRACE`: it does not hang forever.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    Port,
    template_field,
)
from allautimize.application.blocks.data.base import DataBlock, DataSettings
from allautimize.application.blocks.data.store import _fits, _key_field

__all__ = [
    "BatchAdd",
    "BatchAddSettings",
    "BatchAddOutput",
    "BatchTake",
    "BatchTakeSettings",
    "BatchTakeOutput",
    "MAX_BATCH",
    "TAKEOVER_GRACE",
]

#: int: Most items in one batch.
MAX_BATCH = 500
#: timedelta: How long after its window a batch nobody took is given to the next item.
TAKEOVER_GRACE = timedelta(minutes=5)
#: timedelta: How long a batch is kept at all (a forgotten one disappears).
_KEEP = timedelta(days=1)
FIRST_PORT, ADDED_PORT = "first", "added"
_PREFIX = "batch:"


def _batch(data: Any) -> dict[str, Any]:
    """A stored batch: when it was opened, its window and its items."""
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return data
    return {"opened_at": "", "window": 0, "items": []}


def _abandoned(batch: dict[str, Any], now: datetime) -> bool:
    """The first run of the batch had its window and the grace, and did not take it."""
    try:
        opened = datetime.fromisoformat(str(batch["opened_at"]))
    except (KeyError, ValueError):
        return True
    window = timedelta(minutes=int(batch.get("window") or 0))
    return now - opened > window + TAKEOVER_GRACE


class BatchAddSettings(DataSettings):
    """Settings of ``data.batch_add``."""

    key: str = _key_field()
    item: Any = template_field(
        "Что положить",
        examples=["{{ n1.text }}", "{{ n2.field_1 }}"],
        description="Текст или данные одного события",
    )
    window_minutes: int = Field(
        default=2,
        ge=1,
        le=24 * 60,
        title="Окно пачки, минут",
        description="Столько ждёт «Пауза» после «Первый»: нужно, чтобы зависшая пачка не застряла",
    )


class BatchAddOutput(BlockOutput):
    """Output of ``data.batch_add``."""

    first: bool = Field(title="Первый в новой пачке")
    count: int = Field(default=0, title="Сколько в пачке сейчас")


class BatchAdd(DataBlock[BatchAddSettings, BatchAddOutput]):
    """Puts an item into a batch; the first of a new batch goes by «Первый»."""

    type: ClassVar[str] = "data.batch_add"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"window_minutes"})
    title: ClassVar[str] = "Пачка: положить"
    description: ClassVar[str] = (
        "Копит события в одну пачку. Первый в новой пачке идёт по «Первый» — дальше «Пауза» "
        "и «Пачка: забрать»; остальные идут по «Добавлено»."
    )
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FIRST_PORT, "Первый"),
        Port(ADDED_PORT, "Добавлено"),
    )
    Settings = BatchAddSettings
    Output = BatchAddOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"first", "count"})

    async def run(
        self, settings: BatchAddSettings, ctx: ExecutionContext
    ) -> BlockResult[BatchAddOutput]:
        """Add the item atomically.

        Raises:
            FatalError: The batch is full or too big.
        """
        now = datetime.now(UTC)
        state = {"first": False}

        def change(old: Any) -> dict[str, Any]:
            batch = _batch(old)
            if not batch["items"] or _abandoned(batch, now):
                state["first"] = True
                batch = {
                    "opened_at": now.isoformat(),
                    "window": settings.window_minutes,
                    "items": batch["items"],  # an abandoned batch is not lost
                }
            if len(batch["items"]) >= MAX_BATCH:
                raise FatalError(f"В пачке не больше {MAX_BATCH} событий")
            batch["items"] = [*batch["items"], settings.item]
            return dict(_fits(batch))

        store = await ctx.values()
        batch = await store.update_data(_PREFIX + settings.key, change, _KEEP)
        output = BatchAddOutput(first=state["first"], count=len(_batch(batch)["items"]))
        return BlockResult(output, FIRST_PORT if output.first else ADDED_PORT)


class BatchTakeSettings(DataSettings):
    """Settings of ``data.batch_take``."""

    key: str = _key_field()


class BatchTakeOutput(BlockOutput):
    """Output of ``data.batch_take``."""

    items: list[Any] = Field(default_factory=list, title="События пачки", description="По порядку")
    count: int = Field(default=0, title="Сколько событий")
    text: str = Field(default="", title="События текстом", description="По строке на событие")


class BatchTake(DataBlock[BatchTakeSettings, BatchTakeOutput]):
    """Takes the whole batch and empties it."""

    type: ClassVar[str] = "data.batch_take"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Пачка: забрать"
    description: ClassVar[str] = (
        "Забирает всю пачку одним списком и очищает её: следующие события начнут новую."
    )
    Settings = BatchTakeSettings
    Output = BatchTakeOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"count"})

    async def run(
        self, settings: BatchTakeSettings, ctx: ExecutionContext
    ) -> BlockResult[BatchTakeOutput]:
        """Take the items atomically."""
        taken: list[Any] = []

        def change(old: Any) -> dict[str, Any]:
            taken.extend(_batch(old)["items"])
            return {"opened_at": "", "window": 0, "items": []}

        store = await ctx.values()
        await store.update_data(_PREFIX + settings.key, change, _KEEP)
        lines = [
            item if isinstance(item, str) else json.dumps(item, ensure_ascii=False, default=str)
            for item in taken
        ]
        output = BatchTakeOutput(items=taken, count=len(taken), text="\n".join(lines))
        return BlockResult(output)
