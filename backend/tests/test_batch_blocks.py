"""«Пачка: положить» и «Пачка: забрать» (TZ-aurora, этап 9): события → одна пачка, первый забирает,
ничего не теряется и не забирается дважды, брошенная пачка подхватывается.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import sys
import types
import unittest
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.data.batch import MAX_BATCH, TAKEOVER_GRACE  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from tests.test_store_blocks import MemoryStore  # noqa: E402

REGISTRY = default_registry()


def _run(type_: str, store: MemoryStore, **settings: Any) -> Any:
    block = REGISTRY.get(type_, 1)
    ctx = MagicMock(values=AsyncMock(return_value=store))
    return asyncio.run(block.run(block.parse_settings(settings), ctx))


def _add(store: MemoryStore, item: Any, **settings: Any) -> Any:
    return _run("data.batch_add", store, key="камеры", item=item, **settings)


class BatchTest(unittest.TestCase):
    def test_first_waits_others_add(self) -> None:
        store = MemoryStore()
        first = _add(store, "KRD-KP-02.005")
        self.assertEqual((first.port, first.output.count), ("first", 1))
        second = _add(store, "MSK-01.003")
        self.assertEqual((second.port, second.output.count), ("added", 2))
        self.assertEqual(_add(store, "MSK-01.003").output.count, 3)  # repeats are kept
        taken = _run("data.batch_take", store, key="камеры").output
        self.assertEqual(taken.items, ["KRD-KP-02.005", "MSK-01.003", "MSK-01.003"])
        self.assertEqual(taken.text, "KRD-KP-02.005\nMSK-01.003\nMSK-01.003")

    def test_after_take_a_new_batch_starts(self) -> None:
        store = MemoryStore()
        _add(store, "a")
        _run("data.batch_take", store, key="камеры")
        self.assertEqual(_run("data.batch_take", store, key="камеры").output.count, 0)  # not twice
        self.assertEqual(_add(store, "b").port, "first")

    def test_data_items_and_keys(self) -> None:
        store = MemoryStore()
        _add(store, {"site": "money-office.com", "errors": 1})
        _run("data.batch_add", store, key="другая", item="x")
        taken = _run("data.batch_take", store, key="камеры").output
        self.assertEqual(taken.items, [{"site": "money-office.com", "errors": 1}])
        self.assertEqual(taken.text, '{"site": "money-office.com", "errors": 1}')
        self.assertEqual(_run("data.batch_take", store, key="другая").output.items, ["x"])

    def test_abandoned_batch_is_taken_over(self) -> None:
        store = MemoryStore()
        _add(store, "старое", window_minutes=2)
        batch = store.data["batch:камеры"]
        old = datetime.now(UTC) - timedelta(minutes=2) - TAKEOVER_GRACE - timedelta(seconds=5)
        batch["opened_at"] = old.isoformat()
        again = _add(store, "новое")
        self.assertEqual((again.port, again.output.count), ("first", 2))  # nothing lost
        self.assertEqual(_add(store, "ещё").port, "added")

    def test_full_batch(self) -> None:
        store = MemoryStore()
        store.data["batch:камеры"] = {
            "opened_at": datetime.now(UTC).isoformat(),
            "window": 2,
            "items": ["x"] * MAX_BATCH,
        }
        with self.assertRaises(FatalError):
            _add(store, "y")


if __name__ == "__main__":
    unittest.main()
