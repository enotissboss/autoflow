"""Хранилище по ключу (TZ-controls, этап 3): «Список», «Есть в списке?», «Уже было?», «Запись».

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
SQL репозитория (блокировка строки, срок хранения) проверяется на Postgres отдельно.
"""

import asyncio
import sys
import types
import unittest
import uuid
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.data import store as store_module  # noqa: E402
from allautimize.application.blocks.graph import GraphValidator  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.models.app.graph import Graph  # noqa: E402

REGISTRY = default_registry()


class MemoryStore:
    """``ValuesStore`` in memory: data and the last ttl of each key."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.ttl: dict[str, timedelta | None] = {}

    async def get_data(self, key: str) -> Any | None:
        return self.data.get(key)

    async def update_data(self, key: str, change: Any, ttl: timedelta | None) -> Any:
        self.data[key] = change(self.data.get(key))
        self.ttl[key] = ttl
        return self.data[key]

    async def delete(self, key: str) -> bool:
        return self.data.pop(key, None) is not None


def _run(type_: str, store: MemoryStore, **settings: Any) -> Any:
    block = REGISTRY.get(type_, 1)
    ctx = MagicMock(values=AsyncMock(return_value=store))
    return asyncio.run(block.run(block.parse_settings(settings), ctx))


class StoreListTest(unittest.TestCase):
    def test_add_remove_get_clear(self) -> None:
        store = MemoryStore()
        out = _run("store.list", store, key="клиенты", values=["101", 102, " 101 "]).output
        self.assertEqual((out.items, out.added), (["101", "102"], 2))  # no repeats, numbers → text
        out = _run("store.list", store, key="клиенты", values="102\n103").output
        self.assertEqual((out.items, out.added, out.count), (["101", "102", "103"], 1, 3))
        out = _run("store.list", store, key="клиенты", action="remove", values="101").output
        self.assertEqual((out.items, out.removed, out.text), (["102", "103"], 1, "102\n103"))
        out = _run("store.list", store, key="клиенты", action="get").output
        self.assertEqual(out.count, 2)
        out = _run("store.list", store, key="клиенты", action="clear").output
        self.assertEqual((out.count, out.removed), (0, 2))
        self.assertNotIn("клиенты", store.data)

    def test_ttl_and_limits(self) -> None:
        store = MemoryStore()
        _run("store.list", store, key="k", values="a", ttl_hours=48)
        self.assertEqual(store.ttl["k"], timedelta(hours=48))
        with self.assertRaises(FatalError):
            _run("store.list", store, key="k", values=[{"id": 1}])
        with self.assertRaises(FatalError):
            _run("store.list", store, key="k", values="x" * 501)
        with patch.object(store_module, "MAX_ITEMS", 3):
            with self.assertRaises(FatalError):
                _run("store.list", store, key="k", values=["b", "c", "d"])
        with patch.object(store_module, "MAX_DATA_BYTES", 10):
            with self.assertRaises(FatalError):
                _run("store.list", store, key="k2", values=["длинное значение"])


class StoreContainsTest(unittest.TestCase):
    def test_ports(self) -> None:
        store = MemoryStore()
        _run("store.list", store, key="кошельки", values=["TXyz", "0xAbC"])
        yes = _run("store.contains", store, key="кошельки", value="TXyz")
        self.assertEqual((yes.port, yes.output.count), ("yes", 2))
        self.assertEqual(_run("store.contains", store, key="кошельки", value="txyz").port, "no")
        loose = _run("store.contains", store, key="кошельки", value="0xabc", case_sensitive=False)
        self.assertEqual(loose.port, "yes")
        self.assertEqual(_run("store.contains", store, key="нет", value="x").port, "no")


class StoreSeenTest(unittest.TestCase):
    def test_new_then_seen_then_new_after_time(self) -> None:
        store = MemoryStore()
        first = _run("store.seen", store, key="алерты", value="TXyz:frozen", ttl_hours=1)
        again = _run("store.seen", store, key="алерты", value="TXyz:frozen", ttl_hours=1)
        other = _run("store.seen", store, key="алерты", value="TXyz:ok", ttl_hours=1)
        self.assertEqual((first.port, again.port, other.port), ("new", "seen", "new"))
        self.assertEqual(other.output.count, 2)
        # The mark is out: the value is «new» again.
        store.data["алерты"]["TXyz:frozen"] = 0.0
        self.assertEqual(
            _run("store.seen", store, key="алерты", value="TXyz:frozen", ttl_hours=1).port, "new"
        )

    def test_forever_and_limit(self) -> None:
        store = MemoryStore()
        _run("store.seen", store, key="k", value="a", ttl_hours=0)
        self.assertIsNone(store.data["k"]["a"])
        self.assertIsNone(store.ttl["k"])
        self.assertEqual(_run("store.seen", store, key="k", value="a", ttl_hours=0).port, "seen")
        with patch.object(store_module, "MAX_ITEMS", 2):
            for value in ("b", "c"):
                _run("store.seen", store, key="k", value=value, ttl_hours=0)
            self.assertEqual(list(store.data["k"]), ["b", "c"])  # the oldest mark went first


class StoreObjectTest(unittest.TestCase):
    def test_save_get_delete(self) -> None:
        store = MemoryStore()
        key = "заявка:55"
        out = _run(
            "store.object",
            store,
            key=key,
            fields=[{"name": "status", "value": "ждёт"}, {"name": "amount", "value": 1500}],
        ).output
        self.assertEqual((out.data, out.found), ({"status": "ждёт", "amount": "1500"}, False))
        out = _run("store.object", store, key=key, fields=[{"name": "status", "value": "ок"}])
        self.assertEqual(out.output.data, {"status": "ок", "amount": "1500"})  # others stay
        self.assertTrue(out.output.found)
        got = _run("store.object", store, key=key, action="get").output
        self.assertEqual(got.data["status"], "ок")
        self.assertTrue(_run("store.object", store, key=key, action="delete").output.found)
        self.assertFalse(_run("store.object", store, key=key, action="get").output.found)

    def test_field_names_and_empty_save(self) -> None:
        with self.assertRaises(FatalError):
            _run("store.object", MemoryStore(), key="k", fields=[{"name": "статус", "value": "x"}])
        with self.assertRaises(FatalError):
            _run("store.object", MemoryStore(), key="k")


class CommandSchemaTest(unittest.TestCase):
    def test_fsd_commands_publish(self) -> None:
        """Команды «/fsd id X» и проверка ID клиента — из триггера, «Развилки» и хранилища."""
        bot = str(uuid.uuid4())
        node = lambda nid, type_, settings, y: {  # noqa: E731
            "id": nid, "type": type_, "version": 1 if type_ != "telegram.message_received" else 3,
            "ui": {"x": 0, "y": y}, "settings": settings,
        }
        graph = {
            "schema_version": 1,
            "nodes": [
                node("n1", "telegram.message_received", {"credential_id": bot}, 0),
                node("n2", "data.split_text", {"value": "{{ n1.text }}", "separator": " "}, 100),
                node("n3", "condition.switch", {"value": "{{ n2.part_1 }}", "cases": ["/fsd"]}, 200),
                node("n4", "store.list", {"key": "fsd", "values": "{{ n2.part_3 }}"}, 300),
                node("n5", "store.contains", {"key": "fsd", "value": "{{ n2.part_1 }}"}, 300),
                node("n6", "telegram.send_message", {
                    "credential_id": bot, "chat_id": "{{ n1.message.chat.id }}",
                    "text": "Сохранено, всего {{ n4.count }}"}, 400),
            ],
            "edges": [
                {"id": "e1", "source": "n1", "source_port": "default", "target": "n2"},
                {"id": "e2", "source": "n2", "source_port": "default", "target": "n3"},
                {"id": "e3", "source": "n3", "source_port": "case_1", "target": "n4"},
                {"id": "e4", "source": "n3", "source_port": "other", "target": "n5"},
                {"id": "e5", "source": "n4", "source_port": "default", "target": "n6"},
            ],
        }
        issues = GraphValidator(REGISTRY).validate_graph(Graph.model_validate(graph))
        self.assertEqual([(i.type, i.msg) for i in issues], [])


if __name__ == "__main__":
    unittest.main()
