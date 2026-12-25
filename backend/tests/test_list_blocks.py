"""Операции со списками (TZ-controls, этап 4): итог, сортировка, поиск, повторы, сравнение,
новое с прошлого запуска, «в списке» у фильтра.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import sys
import types
import unittest
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.transform.filter_list import listed  # noqa: E402

REGISTRY = default_registry()
WALLETS = [
    {"address": "TA", "network": "tron", "balance": 1200.5, "row": {"Контур": "К1"}},
    {"address": "TB", "network": "tron", "balance": "300", "row": {"Контур": "К2"}},
    {"address": "0xC", "network": "ethereum", "balance": 99.5, "row": {"Контур": "К1"}},
    {"address": "TD", "network": "tron", "balance": None, "row": {"Контур": "К2"}},
]


def _run(type_: str, ctx: Any = None, **settings: Any) -> Any:
    block = REGISTRY.get(type_, 1)
    return asyncio.run(block.run(block.parse_settings(settings), ctx or MagicMock()))


class AggregateTest(unittest.TestCase):
    def test_whole_and_groups(self) -> None:
        out = _run("list.aggregate", items=WALLETS, field="balance", group_by="row.Контур").output
        self.assertEqual((out.sum, out.min, out.max, out.count), (1600.0, 99.5, 1200.5, 3))
        self.assertEqual((out.total, out.skipped), (4, 1))  # None is not a number
        groups = {g.group: (g.sum, g.count) for g in out.groups}
        self.assertEqual(groups, {"К1": (1300.0, 2), "К2": (300.0, 1)})

    def test_empty_list(self) -> None:
        out = _run("list.aggregate", items=[], field="balance").output
        self.assertEqual((out.sum, out.count, out.min), (0.0, 0, None))


class SortFindTest(unittest.TestCase):
    RATES = [
        {"name": "Insight", "rate": "92,10"},
        {"name": "Atom-Exchange", "rate": 91.5},
        {"name": "Чужой", "rate": "нет"},
        {"name": "EastChange", "rate": 93},
    ]

    def test_sort_numbers_and_texts(self) -> None:
        up = _run("list.sort", items=self.RATES, field="rate").output
        self.assertEqual([i["name"] for i in up.items], ["Atom-Exchange", "Insight", "EastChange", "Чужой"])
        down = _run("list.sort", items=self.RATES, field="rate", order="desc").output
        self.assertEqual(down.items[0]["name"], "EastChange")
        by_name = _run("list.sort", items=self.RATES, field="name", compare_as="text").output
        self.assertEqual(by_name.items[0]["name"], "Atom-Exchange")

    def test_place_of_our_site(self) -> None:
        ordered = _run("list.sort", items=self.RATES, field="rate").output.items
        found = _run("list.find", items=ordered, field="name", value="Atom-Exchange")
        self.assertEqual((found.port, found.output.position, found.output.total), ("found", 1, 4))
        missing = _run("list.find", items=ordered, field="name", value="Нет такого")
        self.assertEqual((missing.port, missing.output.position), ("not_found", 0))
        many = _run("list.find", items=self.RATES, field="rate", operator="gt", value="92")
        self.assertEqual(many.output.positions, [1, 4])  # «нет» is skipped, not an error


class UniqueCompareTest(unittest.TestCase):
    def test_repeats(self) -> None:
        rows = [{"email": e} for e in ["a@x", "b@x", "a@x", "a@x", "b@x", "c@x"]]
        out = _run("list.unique", items=rows, field="email", min_count=3).output
        self.assertEqual((out.count, out.total), (3, 6))
        self.assertEqual([(g.value, g.count) for g in out.repeated], [("a@x", 3)])
        two = _run("list.unique", items=rows, field="email").output
        self.assertEqual([g.value for g in two.repeated], ["a@x", "b@x"])

    def test_compare(self) -> None:
        sheet = [{"row": {"Кошелёк": "TA"}}, {"row": {"Кошелёк": "TB"}}]
        transfers = [{"address": "TB"}, {"address": "TX"}]
        out = _run(
            "list.compare",
            first=sheet,
            first_field="row.Кошелёк",
            second=transfers,
            second_field="address",
        ).output
        self.assertEqual(out.only_first, [{"row": {"Кошелёк": "TA"}}])
        self.assertEqual(out.only_second, [{"address": "TX"}])
        self.assertEqual((out.both_count, out.only_first_count), (1, 1))
        loose = _run(
            "list.compare", first=["0xAB"], second=["0xab"], case_sensitive=False
        ).output
        self.assertEqual(loose.both_count, 1)


class ChangesTest(unittest.TestCase):
    def test_new_changed_gone(self) -> None:
        state: dict[str, Any] = {}
        ctx = MagicMock(
            load_state=AsyncMock(side_effect=lambda: state.get("s")),
            save_state=MagicMock(side_effect=lambda s: state.__setitem__("s", s)),
        )
        day1 = [{"ФИО": "Иванов", "Статус": "работает"}, {"ФИО": "Петров", "Статус": "работает"}]
        first = _run("list.changes", ctx, items=day1, key_field="ФИО", watch_field="Статус")
        self.assertTrue(first.output.first_run)
        self.assertEqual(first.output.new, [])  # the first run: nothing is new by default
        self.assertNotIn("работает", str(state["s"]))  # only keys and hashes are kept
        day2 = [
            {"ФИО": "Иванов", "Статус": "уволен"},
            {"ФИО": "Сидоров", "Статус": "работает"},
        ]
        out = _run("list.changes", ctx, items=day2, key_field="ФИО", watch_field="Статус").output
        self.assertEqual([i["ФИО"] for i in out.new], ["Сидоров"])
        self.assertEqual([i["ФИО"] for i in out.changed], ["Иванов"])
        self.assertEqual(out.gone, ["Петров"])
        self.assertFalse(out.first_run)

    def test_first_run_all_new(self) -> None:
        ctx = MagicMock(load_state=AsyncMock(return_value=None), save_state=MagicMock())
        out = _run("list.changes", ctx, items=["a", "b", "a"], first_run="all").output
        self.assertEqual((out.new, out.new_count), (["a", "b"], 2))


class FilterInListTest(unittest.TestCase):
    def test_in_list(self) -> None:
        out = _run(
            "transform.filter_list",
            items=WALLETS,
            field="address",
            operator="in_list",
            value=["TA", "0xC"],
        ).output
        self.assertEqual([i["address"] for i in out.items], ["TA", "0xC"])
        out = _run(
            "transform.filter_list", items=WALLETS, field="address", operator="not_in_list",
            value="TA, TB\n0xC",
        ).output
        self.assertEqual([i["address"] for i in out.items], ["TD"])
        self.assertEqual(listed('["1", 2]'), {"1", "2"})

    def test_limits_and_errors(self) -> None:
        with self.assertRaises(FatalError):
            _run("list.aggregate", items=[{"a": 1}], field="b")
        with self.assertRaises(FatalError):
            _run("list.sort", items=list(range(1001)), field="")


if __name__ == "__main__":
    unittest.main()
