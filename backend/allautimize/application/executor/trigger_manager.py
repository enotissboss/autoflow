"""Index of switched-on automations and their triggers (``Scope.APP``).

An automation may have several triggers: each one is listened to on its own, a run starts
from the trigger that fired (``executions.trigger_node_id``).

Filled by the reconcile (on start and periodically, ``workers/reconciler.py``) and by
the events of the control queue (``consumers/control.py``). The workers read it: the
scheduler takes the schedules, the Telegram listener takes the subscribers of each bot.
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from allautimize.application.blocks.base import (
    BlockError,
    BlockSettings,
    ScheduleTriggerBlock,
    TriggerBlock,
    TriggerKind,
)
from allautimize.application.blocks.graph import GraphValidator
from allautimize.application.executor.trigger_gate import TriggerGate
from allautimize.application.models.app.graph import Graph
from allautimize.application.models.db.automations import ActiveAutomation
from allautimize.core.logger import get_logger

__all__ = ["ActiveTrigger", "TriggerManager"]

logger = get_logger(__name__)


#: frozenset[TriggerKind]: Triggers fed by the polling of a bot.

_TELEGRAM_KINDS = frozenset(
    {TriggerKind.TELEGRAM_MESSAGE, TriggerKind.TELEGRAM_REACTION, TriggerKind.TELEGRAM_CALLBACK}
)


@dataclass(frozen=True)
class ActiveTrigger:
    """Trigger of a switched-on automation.

    Attributes:
        automation_id: Automation.
        owner_id: Owner: the credentials of the trigger are looked up for them only.
        version: Version that runs.
        block: Block of the trigger node.
        settings: Checked settings of the trigger node.
        node_id: Trigger node in the schema.
    """

    automation_id: UUID
    owner_id: UUID
    version: int
    block: TriggerBlock[Any, Any]
    settings: BlockSettings
    node_id: str = ""
    #: TriggerGate | None: Conditions right after the trigger, checked before a run is created.
    gate: TriggerGate | None = None

    def passes(self, output: dict[str, Any]) -> bool:
        """Whether the event leads anywhere: otherwise no run is created (ТЗ «блоки», этап Б)."""
        return self.gate is None or self.gate.passes(output)

    @property
    def kind(self) -> TriggerKind:
        """Source of events of the trigger."""
        return self.block.trigger_kind

    @property
    def credential_id(self) -> UUID | None:
        """Bot of a Telegram trigger."""
        value = getattr(self.settings, "credential_id", None)
        return value if isinstance(value, UUID) else None


class TriggerManager:
    """Switched-on automations of the process. One object per process (``Scope.APP``).

    All methods are synchronous: the index is changed only in the event loop of the process.
    """

    def __init__(self, validator: GraphValidator) -> None:
        """Init an empty index.

        Args:
            validator: Finds the trigger node of a graph.
        """
        self._validator = validator
        self._triggers: dict[UUID, list[ActiveTrigger]] = {}

    def activate(self, automation: ActiveAutomation) -> list[ActiveTrigger]:
        """Add or replace the triggers of a switched-on automation.

        A trigger with wrong settings is skipped with a warning: publication checks them, so
        it is an old or broken version.

        Returns:
            Working triggers; empty if the automation has none.
        """
        triggers = self._build(automation)
        if not triggers:
            self._triggers.pop(automation.id, None)
            return []
        previous = self._triggers.get(automation.id)
        self._triggers[automation.id] = triggers
        if not previous or previous[0].version != triggers[0].version:
            logger.info(
                "Trigger switched on.",
                extra={
                    "context": {
                        "automation_id": str(automation.id),
                        "version": triggers[0].version,
                        "trigger": ", ".join(t.block.type for t in triggers),
                    }
                },
            )
        return triggers

    def deactivate(self, automation_id: UUID) -> None:
        """Remove the trigger of an automation that is switched off or deleted."""
        if self._triggers.pop(automation_id, None) is not None:
            logger.info(
                "Trigger switched off.", extra={"context": {"automation_id": str(automation_id)}}
            )

    def replace(self, automations: list[ActiveAutomation]) -> None:
        """Make the index equal to the switched-on automations from the database (reconcile)."""
        active = {automation.id for automation in automations}
        for automation_id in [known for known in self._triggers if known not in active]:
            self.deactivate(automation_id)
        for automation in automations:
            known = self._triggers.get(automation.id) or []
            moved = bool(known) and known[0].owner_id != automation.owner_id  # new group owner
            if not known or known[0].version != automation.active_version or moved:
                self.activate(automation)

    def schedules(self) -> list[ActiveTrigger]:
        """Triggers by time."""
        return [t for t in self._all() if isinstance(t.block, ScheduleTriggerBlock)]

    def telegram_subscribers(self) -> dict[UUID, list[ActiveTrigger]]:
        """Telegram triggers (messages and reactions) by bot credential: one polling per bot."""
        subscribers: dict[UUID, list[ActiveTrigger]] = {}
        for trigger in self._all():
            telegram = trigger.kind in _TELEGRAM_KINDS
            if telegram and trigger.credential_id is not None:
                subscribers.setdefault(trigger.credential_id, []).append(trigger)
        return subscribers

    def email_subscribers(self) -> dict[UUID, list[ActiveTrigger]]:
        """Triggers «Новое письмо» by mailbox credential: one poll per mailbox."""
        subscribers: dict[UUID, list[ActiveTrigger]] = {}
        for trigger in self._all():
            if trigger.kind == TriggerKind.EMAIL and trigger.credential_id is not None:
                subscribers.setdefault(trigger.credential_id, []).append(trigger)
        return subscribers

    def __len__(self) -> int:
        """Number of switched-on automations with a trigger."""
        return len(self._triggers)

    def _all(self) -> list[ActiveTrigger]:
        return [t for triggers in self._triggers.values() for t in triggers]

    def _build(self, automation: ActiveAutomation) -> list[ActiveTrigger]:
        """Triggers of the active version; a broken one is skipped with a warning."""
        context = {"automation_id": str(automation.id), "version": automation.active_version}
        try:
            graph = Graph.model_validate(automation.graph)
        except ValidationError as error:
            logger.warning(
                "Active version is wrong.", extra={"context": {**context, "error": str(error)}}
            )
            return []
        found = self._validator.find_triggers(graph)
        if not found:
            logger.warning("Active version has no known trigger.", extra={"context": context})
        triggers: list[ActiveTrigger] = []
        for node, block in found:
            if not isinstance(block, TriggerBlock):
                continue
            try:
                settings = block.parse_settings(node.settings)
                gate = TriggerGate.build(graph, node.id, self._validator.registry)
            except (ValidationError, BlockError) as error:
                logger.warning(
                    "Trigger of the active version is wrong.",
                    extra={"context": {**context, "node_id": node.id, "error": str(error)}},
                )
                continue
            triggers.append(
                ActiveTrigger(
                    automation_id=automation.id,
                    owner_id=automation.owner_id,
                    version=automation.active_version,
                    block=block,
                    settings=settings,
                    node_id=node.id,
                    gate=gate,
                )
            )
        return triggers
