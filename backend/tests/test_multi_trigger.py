"""Несколько триггеров в одной автоматизации: проверка схемы, индекс исполнителя, движок.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these checks do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.graph import MAX_TRIGGERS, GraphValidator  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.executor.engine import Engine  # noqa: E402
from allautimize.application.executor.trigger_manager import TriggerManager  # noqa: E402
from allautimize.application.models.app.graph import Graph  # noqa: E402
from allautimize.application.models.db.automations import ActiveAutomation  # noqa: E402

_BOT = "11111111-1111-1111-1111-111111111111"


def _latest(registry: Any, type_: str) -> Any:
    return max((b for b in registry.all() if b.type == type_), key=lambda b: b.version)


class MultiTriggerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.validator = GraphValidator(default_registry())
        r = self.validator.registry
        self.msg = _latest(r, "telegram.message_received")
        self.daily = _latest(r, "schedule.daily")
        self.send = _latest(r, "telegram.send_message")

    def _node(self, id_: str, block: Any, settings: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": id_,
            "type": block.type,
            "version": block.version,
            "ui": {"x": 0, "y": 0},
            "settings": settings,
        }

    def _graph(self, text: str = "Привет") -> Graph:
        """Сообщение (n1) и расписание (n2) ведут в одну отправку (n3)."""
        return Graph.model_validate(
            {
                "schema_version": 1,
                "nodes": [
                    self._node("n1", self.msg, {"credential_id": _BOT}),
                    self._node("n2", self.daily, {"times": ["09:00"]}),
                    self._node(
                        "n3", self.send, {"credential_id": _BOT, "chat_id": 5, "text": text}
                    ),
                ],
                "edges": [
                    {"id": "e1", "source": "n1", "source_port": "default", "target": "n3"},
                    {"id": "e2", "source": "n2", "source_port": "default", "target": "n3"},
                ],
            }
        )

    def _types(self, graph: Graph) -> list[str]:
        return [i.type for i in self.validator.validate_graph(graph)]

    def test_two_triggers_are_valid(self) -> None:
        self.assertEqual(self._types(self._graph()), [])

    def test_data_of_one_trigger_after_merge(self) -> None:
        issues = self.validator.validate_graph(self._graph("{{ n1.text }}"))
        self.assertEqual([i.type for i in issues], ["template.other_trigger"])
        self.assertIn("По расписанию", issues[0].msg)

    def test_no_trigger_and_too_many(self) -> None:
        graph = self._graph()
        no_trigger = Graph.model_validate(
            {**graph.model_dump(by_alias=True), "nodes": [graph.nodes[2]], "edges": []}
        )
        self.assertEqual(self._types(no_trigger), ["graph.trigger_count"])
        many = [
            self._node(f"t{i}", self.daily, {"times": ["09:00"]}) for i in range(MAX_TRIGGERS + 1)
        ]
        self.assertEqual(
            self._types(Graph.model_validate({"nodes": many, "edges": []})), ["graph.trigger_count"]
        )

    def test_edge_into_any_trigger(self) -> None:
        raw = self._graph().model_dump(by_alias=True)
        raw["edges"].append({"id": "e3", "source": "n1", "source_port": "default", "target": "n2"})
        self.assertIn("graph.trigger_input", self._types(Graph.model_validate(raw)))

    def test_manager_listens_to_every_trigger(self) -> None:
        manager = TriggerManager(self.validator)
        automation = ActiveAutomation(
            id=uuid.uuid4(),
            owner_id=uuid.uuid4(),
            active_version=1,
            graph=self._graph().model_dump(by_alias=True),
        )
        triggers = manager.activate(automation)
        self.assertEqual([t.node_id for t in triggers], ["n1", "n2"])
        self.assertEqual([t.node_id for t in manager.schedules()], ["n2"])
        self.assertEqual(
            [t.node_id for subs in manager.telegram_subscribers().values() for t in subs], ["n1"]
        )
        manager.deactivate(automation.id)
        self.assertEqual(len(manager), 0)


class EngineFiredTriggerTest(unittest.IsolatedAsyncioTestCase):
    """Движок выполняет только сработавший триггер, остальные пропускает."""

    async def test_only_fired_trigger_runs(self) -> None:
        graph = MultiTriggerTest("test_two_triggers_are_valid")
        graph.setUp()
        g = graph._graph()
        engine = Engine.__new__(Engine)
        engine._registry = graph.validator.registry  # type: ignore[attr-defined]
        engine._executions = MagicMock(list_steps=AsyncMock(return_value=[]))  # type: ignore[attr-defined]
        engine._keep_lock = AsyncMock()  # type: ignore[method-assign]
        engine._save_step = AsyncMock()  # type: ignore[method-assign]
        result = MagicMock(port="default")
        result.output.model_dump.return_value = {}
        engine._run_step = AsyncMock(return_value=result)  # type: ignore[method-assign]
        execution = MagicMock(trigger_node_id="n2")
        ctx = MagicMock(execution_id=uuid.uuid4())

        await engine._walk(g, ctx, {}, engine._fired(g, execution))

        ran = [call.args[0].id for call in engine._run_step.await_args_list]
        skipped = [call.args[1].id for call in engine._save_step.await_args_list]
        self.assertEqual(ran, ["n2", "n3"])
        self.assertEqual(skipped, ["n1"])

    async def test_old_run_starts_from_first_trigger(self) -> None:
        holder = MultiTriggerTest("test_two_triggers_are_valid")
        holder.setUp()
        engine = Engine.__new__(Engine)
        engine._registry = holder.validator.registry  # type: ignore[attr-defined]
        self.assertEqual(engine._fired(holder._graph(), MagicMock(trigger_node_id=None)), "n1")


if __name__ == "__main__":
    unittest.main()
