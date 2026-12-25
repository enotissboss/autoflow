"""«Запустить для каждого» и триггер «Вызвана из другой автоматизации» (TZ-aurora, этап 8).

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError, TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.flow.call import CALL_DEPTH, MAX_ITEMS  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.executor.context import RunContext  # noqa: E402
from allautimize.application.executor.run_starter import RunStarter  # noqa: E402
from allautimize.application.models.app.graph import Graph  # noqa: E402
from allautimize.application.models.db.automations import ActiveAutomation  # noqa: E402

REGISTRY = default_registry()
BLOCK = REGISTRY.get("flow.run_for_each", 1)
TRIGGER = REGISTRY.get("flow.called", 1)
OWNER, PARENT, CHILD, RUN = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def _child(owner: uuid.UUID = OWNER, with_trigger: bool = True) -> ActiveAutomation:
    nodes = [{"id": "s1", "type": "telegram.send_message", "version": 1, "settings": {}, "ui": {"x": 0, "y": 0}}]
    if with_trigger:
        nodes.insert(0, {"id": "t9", "type": "flow.called", "version": 1, "settings": {}, "ui": {"x": 0, "y": 0}})
    graph = Graph.model_validate({"schema_version": 1, "nodes": nodes, "edges": []})
    # The repository gives the graph as JSON, as the database keeps it.
    raw = graph.model_dump(mode="json", by_alias=True)
    return ActiveAutomation(id=CHILD, owner_id=owner, active_version=4, graph=raw)


def _ctx(child: ActiveAutomation | None, depth: int = 0) -> tuple[RunContext, AsyncMock]:
    ctx = RunContext.__new__(RunContext)
    ctx.automation_id, ctx.execution_id, ctx.owner_id = PARENT, RUN, OWNER
    ctx.trigger_payload = {CALL_DEPTH: depth} if depth else {"message": {}}
    ctx.node_id = "n5"
    starter = AsyncMock(side_effect=lambda *a, **k: uuid.uuid4())
    ctx._starter = MagicMock(start=starter)
    ctx._automations = MagicMock(get_active=AsyncMock(return_value=child))
    return ctx, starter


class CallTest(unittest.IsolatedAsyncioTestCase):
    async def test_one_run_per_item(self) -> None:
        ctx, starter = _ctx(_child())
        ids = await ctx.call_automation(CHILD, [{"user": "@anya"}, "@boris"])
        self.assertEqual(len(ids), 2)
        first = starter.await_args_list[0]
        automation_id, version, payload = first.args
        self.assertEqual((automation_id, version), (CHILD, 4))
        self.assertEqual(payload["item"], {"user": "@anya"})
        self.assertEqual((payload["index"], payload["total"], payload[CALL_DEPTH]), (1, 2, 1))
        self.assertEqual(payload["parent_execution_id"], str(RUN))
        self.assertEqual(first.kwargs["trigger_node_id"], "t9")
        self.assertEqual(first.kwargs["dedup_key"], f"call:{RUN}:n5:1")
        self.assertFalse(first.kwargs["limited"])

    async def test_refusals(self) -> None:
        cases = {
            "чужая": _ctx(_child(owner=uuid.uuid4()))[0],
            "выключена": _ctx(None)[0],
            "нет триггера": _ctx(_child(with_trigger=False))[0],
            "глубина": _ctx(_child(), depth=3)[0],
        }
        for name, ctx in cases.items():
            with self.subTest(name=name), self.assertRaises(FatalError):
                await ctx.call_automation(CHILD, ["x"])
        ctx, _ = _ctx(_child())
        with self.assertRaises(FatalError):
            await ctx.call_automation(PARENT, ["x"])  # itself

    async def test_depth_grows(self) -> None:
        ctx, starter = _ctx(_child(), depth=2)
        await ctx.call_automation(CHILD, ["x"])
        self.assertEqual(starter.await_args.args[2][CALL_DEPTH], 3)


class BlockTest(unittest.IsolatedAsyncioTestCase):
    def _settings(self, items: Any) -> Any:
        return BLOCK.parse_settings({"automation_id": str(CHILD), "items": items})

    async def test_starts_and_counts(self) -> None:
        ctx = MagicMock(call_automation=AsyncMock(return_value=[uuid.uuid4(), uuid.uuid4()]))
        result = await BLOCK.run(self._settings(["a", "b"]), ctx)
        self.assertEqual(result.output.started, 2)
        ctx.call_automation.assert_awaited_once_with(CHILD, ["a", "b"])

    async def test_empty_and_too_long(self) -> None:
        ctx = MagicMock(call_automation=AsyncMock())
        self.assertEqual((await BLOCK.run(self._settings([]), ctx)).output.started, 0)
        ctx.call_automation.assert_not_awaited()
        with self.assertRaises(FatalError):
            await BLOCK.run(self._settings(list(range(MAX_ITEMS + 1))), ctx)

    def test_id_must_be_an_automation_id(self) -> None:
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"automation_id": "Сверка кассы", "items": []})


class TriggerTest(unittest.TestCase):
    def test_trigger_takes_only_calls(self) -> None:
        settings = TRIGGER.parse_settings({})
        payload = {"item": {"chat": -100}, "index": 2, "total": 3, CALL_DEPTH: 1}
        output = TRIGGER.matches(settings, TriggerEvent(TriggerKind.CALL, payload))
        self.assertEqual((output.item, output.index, output.total), ({"chat": -100}, 2, 3))
        self.assertIsNone(TRIGGER.matches(settings, TriggerEvent(TriggerKind.SCHEDULE, payload)))


class StarterTest(unittest.IsolatedAsyncioTestCase):
    async def test_unlimited_start_skips_the_minute_limit(self) -> None:
        executions = MagicMock(create=AsyncMock(return_value=MagicMock(id=uuid.uuid4())))
        limiter = MagicMock(hit=AsyncMock(return_value=30))  # over the limit
        starter = RunStarter(
            executions, MagicMock(publish=AsyncMock()), MagicMock(first_time=AsyncMock(return_value=True)), limiter
        )
        await starter.start(CHILD, 1, {}, "k", OWNER, "t9", limited=False)
        limiter.hit.assert_not_awaited()
        executions.create.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
