"""«Крипто» blocks and lists: networks by address, balances, transfers «new since the last run»,
«Ждать перевод», «Фильтр списка», «Текст по списку», list templates in the engine.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
The explorers are fakes: no network.
"""

import sys
import types
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

try:  # without .env the real settings do not load; the blocks do not need them here
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.crypto.balance import WalletBalance  # noqa: E402
from allautimize.application.blocks.crypto.transfers import WalletTransfers  # noqa: E402
from allautimize.application.blocks.crypto.wait_transfer import WaitTransfer  # noqa: E402
from allautimize.application.blocks.graph import GraphValidator  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.templates import ITEM_REFS, render  # noqa: E402
from allautimize.application.blocks.transform.filter_list import FilterList  # noqa: E402
from allautimize.application.blocks.transform.format_list import FormatList  # noqa: E402
from allautimize.application.blocks.values import parse_number  # noqa: E402
from allautimize.application.models.app.crypto import (  # noqa: E402
    AssetSpec,
    Network,
    Transfer,
    detect_network,
)
from allautimize.application.models.app.graph import Graph  # noqa: E402
from allautimize.application.services.credential_types import (  # noqa: E402
    ExplorerKeyData,
    default_credential_types,
)

TRON = "TDYj4uFFjCGri19QHFtoYESpxYehVX6eWa"
ETH = "0x28C6c06298d514Db089934071355E5743bf21d60"
BTC = "bc1qgdjqv0av3q56jvd82tkdjpy7gdp9ut8tlqmgrpmv24sq90ecnvqqjwvw97"
KEYS = {
    "tronscan_credential_id": "00000000-0000-4000-8000-000000000001",
    "etherscan_credential_id": "00000000-0000-4000-8000-000000000002",
}
ROWS = [
    {"Кошелёк": TRON, "Валюта": "USDT", "Мин баланс": "1 000", "Описание": "Касса"},
    {"Кошелёк": BTC, "Валюта": "BTC", "Мин баланс": "0,5", "Описание": "Холодный"},
    {"Кошелёк": "не адрес", "Валюта": "USDT", "Мин баланс": "1", "Описание": "Ошибка"},
]


class FakeExplorer:
    def __init__(self, transfers: list[Transfer] | None = None) -> None:
        self.balances = {TRON: Decimal("250.5"), BTC: Decimal("0.25"), ETH: Decimal("12500")}
        self.list = transfers or []

    async def balance(self, address: str, asset: AssetSpec) -> Decimal:
        return self.balances[address]

    async def transfers(self, address: str, asset: AssetSpec, since: datetime) -> list[Transfer]:
        return [t for t in self.list if t.time >= since]


class FakeContext:
    def __init__(self, explorer: FakeExplorer, is_test: bool = False) -> None:
        self.explorer_ = explorer
        self.is_test = is_test
        self.state: dict[str, Any] | None = None
        self.saved: dict[str, Any] | None = None
        self.networks: list[Network] = []

    async def explorer(self, network: Network, credential_id: Any) -> FakeExplorer:
        self.networks.append(network)
        return self.explorer_

    async def load_state(self) -> dict[str, Any] | None:
        return self.state

    def save_state(self, state: dict[str, Any]) -> None:
        self.saved = state


def transfer(amount: str, minutes_ago: float, tx: str, incoming: bool = True) -> Transfer:
    return Transfer(
        tx_hash=tx,
        time=datetime.now(UTC) - timedelta(minutes=minutes_ago),
        from_address="TSender11111111111111111111111111",
        to_address=TRON,
        amount=Decimal(amount),
        incoming=incoming,
    )


class NetworksTest(unittest.TestCase):
    def test_network_by_address(self) -> None:
        self.assertEqual(detect_network(TRON), Network.TRON)
        self.assertEqual(detect_network(ETH), Network.ETHEREUM)
        self.assertEqual(detect_network(BTC), Network.BITCOIN)
        self.assertIsNone(detect_network("hello"))

    def test_numbers_as_in_a_sheet(self) -> None:
        self.assertEqual(parse_number("1 000"), Decimal("1000"))
        self.assertEqual(parse_number("0,5"), Decimal("0.5"))
        self.assertEqual(parse_number("1 234,56"), Decimal("1234.56"))
        self.assertIsNone(parse_number("нет"))

    def test_explorer_credentials(self) -> None:
        types_ = default_credential_types()
        self.assertIsNotNone(types_.get("tronscan"))
        self.assertIsNotNone(types_.get("etherscan"))
        self.assertEqual(
            ExplorerKeyData.model_validate({"api_key": " abcd-1234-efgh-5678 "})
            .api_key.get_secret_value(),
            "abcd-1234-efgh-5678",
        )
        with self.assertRaises(ValueError):
            ExplorerKeyData.model_validate({"api_key": "with space inside key"})


class BalanceTest(unittest.IsolatedAsyncioTestCase):
    async def test_rows_of_a_sheet(self) -> None:
        block = WalletBalance()
        settings = block.parse_settings(
            {**KEYS, "rows": ROWS, "address_field": "Кошелёк", "asset_field": "Валюта"}
        )
        ctx = FakeContext(FakeExplorer())
        result = await block.run(settings, ctx)  # type: ignore[arg-type]
        items = result.output.items
        self.assertEqual([i["balance"] for i in items], [250.5, 0.25, None])
        self.assertEqual(items[0]["row"]["Описание"], "Касса")
        self.assertEqual(items[2]["error"], "Неизвестный формат адреса")
        self.assertEqual((result.output.count, result.output.error_count), (3, 1))
        self.assertEqual(ctx.networks, [Network.TRON, Network.BITCOIN])

    async def test_one_address(self) -> None:
        block = WalletBalance()
        settings = block.parse_settings({**KEYS, "address": ETH, "asset": "USDT"})
        result = await block.run(settings, FakeContext(FakeExplorer()))  # type: ignore[arg-type]
        self.assertEqual(result.output.balance, 12500.0)


class ListsTest(unittest.IsolatedAsyncioTestCase):
    ITEMS = [
        {"balance": 250.5, "row": {"Мин баланс": "1 000", "Описание": "Касса <1>"}},
        {"balance": 0.25, "row": {"Мин баланс": "0,5", "Описание": "Холодный"}},
        {"balance": 75.25, "row": {"Мин баланс": "50", "Описание": "Запас"}},
        {"balance": None, "row": {"Мин баланс": "1", "Описание": "Ошибка"}},
    ]

    async def test_filter_by_a_field_of_the_row(self) -> None:
        block = FilterList()
        settings = block.parse_settings(
            {"items": self.ITEMS, "field": "balance", "operator": "lt", "value_field": "row.Мин баланс"}
        )
        result = await block.run(settings, MagicMock())
        self.assertEqual([i["row"]["Описание"] for i in result.output.items], ["Касса <1>", "Холодный"])
        self.assertEqual((result.output.count, result.output.total), (2, 4))

    async def test_text_of_a_list(self) -> None:
        block = FormatList()
        settings = block.parse_settings(
            {
                "items": self.ITEMS[:3],
                "header": "Ниже минимума:",
                "template": "{{ index }}. {{ item.row.Описание }}: {{ item.balance }} (мин. {{ item.row.Мин баланс }})",
                "max_lines": 2,
            }
        )
        result = await block.run(settings, MagicMock())
        self.assertEqual(
            result.output.text,
            "Ниже минимума:\n1. Касса <1>: 250.5 (мин. 1 000)\n2. Холодный: 0.25 (мин. 0,5)\n… и ещё 1",
        )
        empty = block.parse_settings({"items": [], "empty_text": "Нарушений нет"})
        self.assertEqual((await block.run(empty, MagicMock())).output.text, "Нарушений нет")

    async def test_missing_field_of_an_element(self) -> None:
        block = FormatList()
        settings = block.parse_settings({"items": [{"a": 1}], "template": "{{ item.b }}"})
        with self.assertRaises(FatalError):
            await block.run(settings, MagicMock())


class TransfersTest(unittest.IsolatedAsyncioTestCase):
    SETTINGS = {**KEYS, "address": TRON, "asset": "USDT", "period": "new", "direction": "any"}

    async def test_first_run_only_remembers(self) -> None:
        block = WalletTransfers()
        ctx = FakeContext(FakeExplorer([transfer("900", 5, "old")]))
        result = await block.run(block.parse_settings(self.SETTINGS), ctx)  # type: ignore[arg-type]
        self.assertTrue(result.output.first_run)
        self.assertEqual(result.output.count, 0)
        self.assertIsNotNone(ctx.saved)

        later = FakeContext(FakeExplorer([transfer("900", 5, "old"), transfer("700", -1, "new")]))
        later.state = ctx.saved
        again = await block.run(block.parse_settings(self.SETTINGS), later)  # type: ignore[arg-type]
        self.assertFalse(again.output.first_run)
        self.assertEqual([i["hash"] for i in again.output.items], ["new"])

        third = FakeContext(later.explorer_)
        third.state = later.saved
        repeat = await block.run(block.parse_settings(self.SETTINGS), third)  # type: ignore[arg-type]
        self.assertEqual(repeat.output.count, 0)  # one transfer comes once

    async def test_test_run_shows_a_day_and_saves_nothing(self) -> None:
        block = WalletTransfers()
        ctx = FakeContext(FakeExplorer([transfer("900", 60, "a"), transfer("5", 3000, "b")]), True)
        result = await block.run(block.parse_settings(self.SETTINGS), ctx)  # type: ignore[arg-type]
        self.assertEqual([i["hash"] for i in result.output.items], ["a"])


class WaitTransferTest(unittest.IsolatedAsyncioTestCase):
    async def test_found_once(self) -> None:
        block = WaitTransfer()
        settings = block.parse_settings(
            {**KEYS, "address": TRON, "asset": "USDT", "amount": "1 234,5", "direction": "in"}
        )
        claimed: set[str] = set()

        class Poll:
            automation_id = uuid4()
            execution_id = uuid4()
            owner_id = uuid4()
            waiting_since = datetime.now(UTC) - timedelta(minutes=1)

            async def explorer(self, network: Network, credential_id: Any) -> FakeExplorer:
                return FakeExplorer([transfer("1234.5", 0, "tx1"), transfer("10", 0, "tx2")])

            async def claim(self, tx_hash: str) -> bool:
                if tx_hash in claimed:
                    return False
                claimed.add(tx_hash)
                return True

        found = await block.poll(settings, Poll())  # type: ignore[arg-type]
        assert found is not None
        self.assertEqual((found.port, found.output.hash), ("found", "tx1"))
        self.assertIsNone(await block.poll(settings, Poll()))  # type: ignore[arg-type]
        self.assertEqual(block.on_timeout(settings).port, "timeout")


class ListTemplatesTest(unittest.TestCase):
    def test_engine_keeps_item_templates(self) -> None:
        outputs = {"n2": {"count": 2.0, "items": [1, 2]}}
        self.assertEqual(
            render("{{ item.url }} {{ n2.count }} из {{ index }}", outputs, ITEM_REFS),
            "{{ item.url }} 2 из {{ index }}",
        )
        self.assertEqual(render("{{ n2.items }}", outputs), [1, 2])

    def test_item_templates_only_in_a_list_block(self) -> None:
        def node(nid: str, type_: str, settings: dict[str, Any]) -> dict[str, Any]:
            return {"id": nid, "type": type_, "version": 1, "settings": settings, "ui": {"x": 0, "y": 0}}

        graph = Graph.model_validate(
            {
                "schema_version": 1,
                "nodes": [
                    node("n1", "schedule.interval", {}),
                    node("n2", "transform.format_list", {"items": "[1, 2]", "template": "{{ item.url }}"}),
                    node("n3", "telegram.send_message", {"text": "{{ item.url }} {{ n2.text }}"}),
                ],
                "edges": [
                    {"id": "e1", "source": "n1", "target": "n2"},
                    {"id": "e2", "source": "n2", "target": "n3"},
                ],
            }
        )
        issues = GraphValidator(default_registry()).validate_graph(graph)
        item_issues = [i for i in issues if i.type == "template.item_outside_list"]
        self.assertEqual([i.loc for i in item_issues], [("nodes", "n3", "settings", "text")])
        self.assertFalse([i for i in issues if i.loc[:2] == ("nodes", "n2") and "template" in i.type])


if __name__ == "__main__":
    unittest.main()
