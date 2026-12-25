"""История завершённого запуска: данные запуска не хранятся, остаётся сводка шага.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
import uuid
from datetime import UTC, datetime
from time import monotonic
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.history import (  # noqa: E402
    CUT_KEY,
    HIDDEN,
    MAX_LIST_ITEMS,
    MAX_SUMMARY_BYTES,
    summarize,
)
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.executor.engine import Engine  # noqa: E402
from allautimize.application.models.app.graph import Node  # noqa: E402
from allautimize.application.models.db.executions import StepStatus  # noqa: E402

REGISTRY = default_registry()

MESSAGE = {
    "message_id": 1201,
    "text": "КБ Время сделки: в очереди 5, в кассе 3",
    "date": "2026-10-26T09:12:00+00:00",
    "chat": {"id": -1001234567890, "type": "supergroup", "title": "Время сделки 2.0"},
    "from": {"id": 777000, "username": "ivanov", "first_name": "Иван"},
}


def _block(type_: str, version: int = 1) -> Any:
    block = REGISTRY.get(type_, version)
    assert block is not None, type_
    return block


def _paths(schema: dict[str, Any], prefix: str = "") -> set[str]:
    """All paths of an output schema: ``a.b``, ``list[]``, ``list[].x``."""
    found: set[str] = set()
    for option in schema.get("anyOf", []):
        if option.get("type") != "null":
            found |= _paths(option, prefix)
    for key, sub in schema.get("properties", {}).items():
        path = f"{prefix}.{key}" if prefix else key
        found.add(path)
        found |= _paths(sub, path)
    if "items" in schema:
        found.add(f"{prefix}[]")
        found |= _paths(schema["items"], f"{prefix}[]")
    if schema.get("type") == "object" and not schema.get("properties"):
        found.add(f"{prefix}.*")  # free object (crypto items): any field inside
    return found


def _exists(path: str, paths: set[str]) -> bool:
    """Whether an allowed path is in the output (or inside its free object)."""
    return path in paths or any(
        free.endswith(".*") and path.startswith(free[:-1]) for free in paths
    )


class SummarizeTest(unittest.TestCase):
    """Сводка по умолчанию ничего содержательного не хранит."""

    def test_texts_and_lists_become_sizes(self) -> None:
        summary = summarize(
            {"text": "секрет", "empty": "", "items": [1, 2, 3], "count": 3, "ok": True, "x": None},
            frozenset(),
        )
        self.assertEqual(
            summary,
            {
                "text": "<текст, 6 симв.>",
                "empty": "",
                "items": "<список, 3 эл.>",
                "count": 3,
                "ok": True,
                "x": None,
            },
        )

    def test_numbers_of_a_person_are_hidden(self) -> None:
        summary = summarize({"message": MESSAGE, "user": {"id": 42}}, frozenset())
        self.assertEqual(summary["message"]["from"], {"id": HIDDEN, "username": "<текст, 6 симв.>",
                                                      "first_name": "<текст, 4 симв.>"})
        self.assertEqual(summary["user"], {"id": HIDDEN})
        self.assertEqual(summary["message"]["chat"]["id"], MESSAGE["chat"]["id"])
        self.assertEqual(summary["message"]["message_id"], 1201)

    def test_allowed_paths_and_open_lists(self) -> None:
        output = {
            "found": [{"name": "АР", "message_id": 5, "text": "секрет"}] * (MAX_LIST_ITEMS + 2),
            "missing": ["Краснодар"],
        }
        summary = summarize(output, frozenset({"found[].name", "missing"}))
        self.assertEqual(summary["missing"], ["Краснодар"])
        self.assertEqual(len(summary["found"]), MAX_LIST_ITEMS + 1)
        # Inside an open list only allowed fields and numbers: no marks for the text.
        self.assertEqual(summary["found"][0], {"name": "АР", "message_id": 5})
        self.assertEqual(summary["found"][-1], "<и ещё 2 эл.>")

    def test_big_summary_is_cut(self) -> None:
        output = {"missing": ["x" * 1000] * 100, "count": 100}
        summary = summarize(output, frozenset({"missing"}))
        self.assertIn(CUT_KEY, summary)
        self.assertEqual(summary["missing"], "<список, 100 эл.>")
        self.assertEqual(summary["count"], 100)
        many = summarize({f"f{i}": "x" for i in range(2000)}, frozenset())
        self.assertEqual(list(many), [CUT_KEY])


class BlockHistoryTest(unittest.TestCase):
    """Поля, которые блоки разрешают хранить, и сводки блоков «Контроля отчётов»."""

    def test_history_fields_exist_in_outputs(self) -> None:
        for block in REGISTRY.all():
            with self.subTest(block=f"{block.type} v{block.version}"):
                paths = _paths(block.output_schema())
                missing = [p for p in block.history_fields if not _exists(p, paths)]
                self.assertEqual(missing, [])

    def test_empty_output_of_every_block_fits(self) -> None:
        for block in REGISTRY.all():
            with self.subTest(block=f"{block.type} v{block.version}"):
                summary = block.history_output({})
                self.assertLessEqual(len(str(summary)), MAX_SUMMARY_BYTES)

    def test_read_history_keeps_only_sizes(self) -> None:
        output = {"messages": [MESSAGE] * 312, "count": 312, "since": "2026-10-25T07:00:00+00:00"}
        summary = _block("telegram.read_history").history_output(output)
        self.assertEqual(
            summary,
            {"messages": "<список, 312 эл.>", "count": 312, "since": output["since"]},
        )

    def test_find_keywords_keeps_decisions(self) -> None:
        output = {
            "all_found": False,
            "found": [{"name": "АР", "message_id": 1201, "text": MESSAGE["text"], "item": MESSAGE}],
            "found_names": ["АР"],
            "missing": ["Краснодар"],
            "missing_text": "Краснодар",
            "message_ids": [1201],
            "date": "26.10.2026",
            "checked": 312,
        }
        summary = _block("data.find_keywords").history_output(output)
        self.assertEqual(summary["missing"], ["Краснодар"])
        self.assertEqual(summary["message_ids"], [1201])
        self.assertEqual(summary["found"][0]["name"], "АР")
        self.assertEqual(summary["found"][0]["message_id"], 1201)
        self.assertNotIn("КБ", str(summary))
        self.assertNotIn("ivanov", str(summary))

    def test_wallets_keep_errors_without_addresses(self) -> None:
        def wallet(i: int) -> dict[str, Any]:
            address = f"TESbXi1xZXKaaRDpyYFiNjT1KT{i:08d}"
            return {
                "address": address,
                "network": "tron",
                "asset": "USDT",
                "balance": None if i == 7 else 1000.5 + i,
                "url": f"https://tronscan.org/#/address/{address}",
                "error": "Tronscan не ответил" if i == 7 else "",
                "row": {"Кошелёк": address, "Описание": f"Кошелёк клиента {i}", "Лимит": "1000"},
            }

        items = [wallet(i) for i in range(MAX_LIST_ITEMS)]
        output = {"items": items, "balance": None, "count": MAX_LIST_ITEMS, "error_count": 1}
        summary = _block("crypto.balance").history_output(output)
        self.assertNotIn(CUT_KEY, summary)
        self.assertEqual(summary["error_count"], 1)
        self.assertEqual(
            summary["items"][7],
            {
                "network": "tron",
                "asset": "USDT",
                "balance": None,
                "url": items[7]["url"],
                "error": "Tronscan не ответил",
            },
        )
        self.assertEqual(summary["items"][0]["balance"], 1000.5)
        self.assertNotIn("Описание", str(summary))
        self.assertNotIn('"address"', str(summary).replace("'", '"'))

    def test_message_trigger_keeps_the_chat(self) -> None:
        # Подсказка чатов на сайте берёт message.chat из данных триггера прошлых запусков.
        summary = _block("telegram.message_received", 3).history_output(
            {"message": MESSAGE, "text": MESSAGE["text"], "has_photo": False, "photo": None}
        )
        self.assertEqual(summary["message"]["chat"], MESSAGE["chat"])
        self.assertEqual(summary["message"]["from"]["id"], HIDDEN)
        self.assertNotIn("КБ", str(summary))
        self.assertNotIn("Иван", str(summary))


class EngineSummaryTest(unittest.IsolatedAsyncioTestCase):
    """Движок пишет сводку шага рабочего запуска; у тестового запуска сводки нет."""

    async def _saved(self, is_test: bool, node: Node, **kwargs: Any) -> Any:
        engine = Engine.__new__(Engine)
        engine._registry = REGISTRY  # type: ignore[attr-defined]
        engine._metrics = MagicMock()  # type: ignore[attr-defined]
        engine._executions = MagicMock(save_step=AsyncMock())  # type: ignore[attr-defined]
        ctx = MagicMock(execution_id=uuid.uuid4(), is_test=is_test)
        await engine._save_step(
            ctx, node, StepStatus.SUCCESS, datetime.now(UTC), monotonic(), **kwargs
        )
        return engine._executions.save_step.await_args.args[0]

    async def test_working_run_gets_a_summary(self) -> None:
        node = Node(
            id="n3",
            type="data.find_keywords",
            version=1,
            settings={"items": "{{ n2.messages }}", "field": "text", "rules": []},
            ui={"x": 0, "y": 0},
        )
        rendered = {**node.settings, "items": [MESSAGE]}
        cmd = await self._saved(False, node, input_=rendered, output={"missing": ["АР"]})
        self.assertEqual(cmd.input, rendered)  # while the run goes on — everything
        self.assertEqual(cmd.summary["input"]["items"], "{{ n2.messages }}")
        self.assertEqual(cmd.summary["output"], {"missing": ["АР"]})
        self.assertNotIn("trigger", cmd.summary)

    async def test_trigger_step_is_marked(self) -> None:
        node = Node(id="n1", type="telegram.message_received", version=3, settings={}, ui={"x": 0, "y": 0})
        cmd = await self._saved(False, node, input_={}, output={"message": MESSAGE})
        self.assertIs(cmd.summary["trigger"], True)
        self.assertEqual(cmd.summary["output"]["message"]["text"], "<текст, 39 симв.>")

    async def test_test_run_keeps_everything(self) -> None:
        node = Node(id="n2", type="telegram.read_history", version=1, settings={}, ui={"x": 0, "y": 0})
        cmd = await self._saved(True, node, input_={}, output={"messages": [MESSAGE]})
        self.assertIsNone(cmd.summary)
        self.assertEqual(cmd.output, {"messages": [MESSAGE]})

    async def test_skipped_step_has_no_summary(self) -> None:
        node = Node(id="n2", type="telegram.read_history", version=1, settings={}, ui={"x": 0, "y": 0})
        self.assertIsNone((await self._saved(False, node)).summary)


if __name__ == "__main__":
    unittest.main()
