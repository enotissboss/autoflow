"""«Запустить для каждого» and its trigger «Вызвана из другой автоматизации» (TZ-aurora, этап 8).

Instead of a loop in the graph: one automation starts another switched-on automation of the owner
once per item of a list. Each item is a run of its own — with its pauses, waits and deadlines
(«a deadline per cashier of the schedule») and its own history. The runs wait in the queue of the
owner like any others (``EXECUTOR__USER_MAX_RUNNING`` at once).
"""

from typing import Any, ClassVar
from uuid import UUID

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    TriggerBlock,
    TriggerEvent,
    TriggerKind,
    template_field,
)
from allautimize.application.blocks.values import ListValue, list_template_field

__all__ = [
    "CalledTrigger",
    "CalledSettings",
    "CalledOutput",
    "RunForEach",
    "RunForEachSettings",
    "RunForEachOutput",
    "CALL_TRIGGER",
    "CALL_DEPTH",
    "MAX_CALL_DEPTH",
    "MAX_ITEMS",
]

#: str: Type of the trigger a called automation must have.
CALL_TRIGGER = "flow.called"
#: str: Key of the trigger payload: how deep the run is in a chain of calls.
CALL_DEPTH = "call_depth"
#: int: Deepest chain of calls (A starts B starts C…): no endless chains.
MAX_CALL_DEPTH = 3
#: int: Most items of one «Запустить для каждого».
MAX_ITEMS = 200


class CalledSettings(BlockSettings):
    """Settings of ``flow.called``: none, the calling automation chooses the items."""


class CalledOutput(BlockOutput):
    """Output of ``flow.called``: the item of the list and where it came from."""

    item: Any = Field(default=None, title="Элемент списка", description="{{ n1.item }}")
    index: int = Field(default=1, title="Номер элемента (с 1)")
    total: int = Field(default=1, title="Сколько элементов в списке")
    parent_automation_id: str = Field(default="", title="Какая автоматизация запустила")
    parent_execution_id: str = Field(default="", title="Какой её запуск")
    call_depth: int = Field(default=1, title="Глубина вызова")


class CalledTrigger(TriggerBlock[CalledSettings, CalledOutput]):
    """Starts the automation from «Запустить для каждого» of another automation."""

    type: ClassVar[str] = CALL_TRIGGER
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Вызвана из другой автоматизации"
    description: ClassVar[str] = (
        "Запускает автоматизацию из блока «Запустить для каждого» другой автоматизации: "
        "по запуску на каждый элемент списка. Автоматизация должна быть включена."
    )
    trigger_kind: ClassVar[TriggerKind] = TriggerKind.CALL
    Settings = CalledSettings
    Output = CalledOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {"index", "total", "parent_automation_id", "parent_execution_id", "call_depth"}
    )

    def matches(self, settings: CalledSettings, event: TriggerEvent) -> CalledOutput | None:
        """A call is always for this trigger: the calling block chose it."""
        if event.kind != TriggerKind.CALL:
            return None
        return self.parse_output(dict(event.payload))


class RunForEachSettings(BlockSettings):
    """Settings of ``flow.run_for_each``."""

    automation_id: str = template_field(
        "ID автоматизации",
        min_length=1,
        examples=["0b6f8c2e-1d3a-4f5b-9c7d-2e4a6b8c0d1f"],
        description="Из адреса автоматизации на сайте; у неё — триггер «Вызвана из другой»",
    )
    items: ListValue = list_template_field(
        "Список (по запуску на элемент)",
        examples=["{{ n2.rows }}", "{{ n3.usernames }}"],
    )

    @field_validator("automation_id")
    @classmethod
    def _uuid(cls, value: str) -> str:
        text = value.strip()
        try:
            UUID(text)
        except ValueError as error:
            raise ValueError("Нужен ID автоматизации из адреса на сайте") from error
        return text


class RunForEachOutput(BlockOutput):
    """Output of ``flow.run_for_each``."""

    started: int = Field(default=0, title="Сколько запусков начато")
    run_ids: list[str] = Field(default_factory=list, title="ID запусков")


class RunForEach(Block[RunForEachSettings, RunForEachOutput]):
    """Starts another automation once per item of a list."""

    type: ClassVar[str] = "flow.run_for_each"
    version: ClassVar[int] = 1
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Запустить для каждого"
    description: ClassVar[str] = (
        "Запускает другую включённую автоматизацию по разу на каждый элемент списка — "
        "у каждого свой запуск, свои ожидания и сроки. Не больше 200 элементов."
    )
    timeout: ClassVar[float] = 120.0
    Settings = RunForEachSettings
    Output = RunForEachOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"started"})

    async def run(
        self, settings: RunForEachSettings, ctx: ExecutionContext
    ) -> BlockResult[RunForEachOutput]:
        """Start the runs.

        Raises:
            FatalError: The list is too long, or the automation cannot be called.
        """
        if len(settings.items) > MAX_ITEMS:
            raise FatalError(
                f"В списке {len(settings.items)} элементов — не больше {MAX_ITEMS} за раз"
            )
        if not settings.items:
            return BlockResult(RunForEachOutput())
        ids = await ctx.call_automation(UUID(settings.automation_id), list(settings.items))
        return BlockResult(RunForEachOutput(started=len(ids), run_ids=[str(i) for i in ids]))
