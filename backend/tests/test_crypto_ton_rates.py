"""Крипто и курсы (TZ-controls, этап 7): сеть TON (TonAPI), «Курс криптовалюты», все активы и
USD в «Баланс кошелька», «Найти адрес по хвосту».

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import json
import sys
import types
import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError, HttpReply  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.clients.tonapi import TonApiClient, ton_friendly, ton_raw  # noqa: E402
from allautimize.application.executor.explorers import ExplorerClients, explorer_of  # noqa: E402
from allautimize.application.models.app.crypto import (  # noqa: E402
    ASSETS,
    USDT_TON,
    Network,
    detect_network,
)

REGISTRY = default_registry()
FOUNDATION = "EQCD39VS5jcptHL8vMjEXrzGaRcCVYto7HUn4bpAOg8xqB2N"
OTHER = ton_friendly("0:" + "ab" * 32)
TON, USDT = [a for a in ASSETS if a.network == Network.TON]


def _run(type_: str, ctx: Any, **settings: Any) -> Any:
    block = REGISTRY.get(type_, 1)
    return asyncio.run(block.run(block.parse_settings(settings), ctx))


class TonAddressTest(unittest.TestCase):
    def test_forms(self) -> None:
        raw = ton_raw(USDT_TON)
        self.assertEqual(raw, "0:b113a994b5024a16719f69139328eb759596c38a25f59028b146fecdc3621dfe")
        self.assertEqual(ton_friendly(raw, bounceable=True), USDT_TON)
        self.assertEqual(ton_raw(ton_friendly(raw)), raw)  # UQ… is the same address
        for form in (USDT_TON, raw, ton_friendly(raw)):
            self.assertEqual(detect_network(form), Network.TON)
        with self.assertRaises(FatalError):
            ton_raw(USDT_TON[:-1] + ("A" if USDT_TON[-1] != "A" else "B"))  # wrong checksum


class TonApiTest(unittest.TestCase):
    def setUp(self) -> None:
        self.http = MagicMock(get=AsyncMock())
        self.client = TonApiClient(self.http)

    def test_balances(self) -> None:
        self.http.get.return_value = {"balance": 2_500_000_000}
        self.assertEqual(asyncio.run(self.client.balance("", FOUNDATION, TON)), Decimal("2.5"))
        fake_usdt = {"balance": "999", "jetton": {"address": OTHER, "decimals": 6}}
        real = {"balance": "1500000", "jetton": {"address": ton_raw(USDT_TON), "decimals": 6}}
        self.http.get.return_value = {"balances": [fake_usdt, real]}
        self.assertEqual(asyncio.run(self.client.balance("k", FOUNDATION, USDT)), Decimal("1.5"))
        self.assertEqual(self.http.get.await_args.kwargs["headers"], {"Authorization": "Bearer k"})
        self.http.get.return_value = None  # no account yet
        self.assertEqual(asyncio.run(self.client.balance("", FOUNDATION, TON)), Decimal(0))

    def test_transfers(self) -> None:
        me, now = ton_raw(FOUNDATION), int(datetime.now(UTC).timestamp())
        self.http.get.return_value = {
            "events": [
                {
                    "event_id": "e1",
                    "timestamp": now,
                    "actions": [
                        {
                            "type": "TonTransfer",
                            "status": "ok",
                            "TonTransfer": {
                                "sender": {"address": ton_raw(OTHER)},
                                "recipient": {"address": me},
                                "amount": 3_000_000_000,
                            },
                        },
                        {
                            "type": "JettonTransfer",
                            "status": "ok",
                            "JettonTransfer": {
                                "sender": {"address": me},
                                "recipient": {"address": ton_raw(OTHER)},
                                "amount": "7000000",
                                "jetton": {"address": ton_raw(USDT_TON), "decimals": 6},
                            },
                        },
                    ],
                }
            ]
        }
        since = datetime.now(UTC) - timedelta(days=1)
        ton = asyncio.run(self.client.transfers("", FOUNDATION, TON, since))
        self.assertEqual([(t.amount, t.incoming, t.from_address) for t in ton], [(Decimal(3), True, OTHER)])
        usdt = asyncio.run(self.client.transfers("", FOUNDATION, USDT, since))
        self.assertEqual([(t.amount, t.incoming) for t in usdt], [(Decimal(7), False)])

    def test_explorer_without_key(self) -> None:
        clients = ExplorerClients(MagicMock(), MagicMock(), MagicMock(), self.client)
        bound = asyncio.run(explorer_of(Network.TON, None, MagicMock(), MagicMock(), clients, MagicMock()))
        self.assertEqual(bound._key, "")  # type: ignore[attr-defined]
        self.assertEqual(bound._slot_key, "explorer:ton")  # type: ignore[attr-defined]


def _http(body: dict[str, Any]) -> Any:
    http = MagicMock(request=AsyncMock(return_value=HttpReply(200, content=json.dumps(body).encode())))
    return MagicMock(http=AsyncMock(return_value=http)), http


class RateTest(unittest.TestCase):
    def test_rates(self) -> None:
        ctx, http = _http({"bitcoin": {"usd": 81081}, "the-open-network": {"usd": 1.24}})
        out = _run("crypto.rate", ctx, coins="BTC, ton, nope-coin").output
        self.assertEqual(out.rates, {"BTC": 81081.0, "TON": 1.24})
        self.assertEqual(out.missing, ["nope-coin"])
        params = dict(http.request.await_args.kwargs["params"])
        self.assertEqual(params["ids"], "bitcoin,nope-coin,the-open-network")
        self.assertEqual(http.request.await_args.kwargs["rate"], ("coingecko", 1))
        with self.assertRaises(FatalError):
            _run("crypto.rate", ctx, coins="BTC/ETH")


class BalanceAllAssetsTest(unittest.TestCase):
    def test_all_assets_in_usd(self) -> None:
        explorer = MagicMock(balance=AsyncMock(side_effect=[Decimal(10), Decimal("2.5")]))
        ctx, _ = _http({"the-open-network": {"usd": 2.0}, "tether": {"usd": 1.0}})
        ctx.explorer = AsyncMock(return_value=explorer)
        out = _run("crypto.balance", ctx, address=FOUNDATION, all_assets=True, in_usd=True).output
        item = out.items[0]
        self.assertEqual([(b["asset"], b["balance"], b["usd"]) for b in item["balances"]], [("TON", 10.0, 20.0), ("USDT", 2.5, 2.5)])
        self.assertEqual((item["usd"], out.usd_total, item["error"]), (22.5, 22.5, ""))

    def test_usd_of_one_asset_and_no_rates(self) -> None:
        explorer = MagicMock(balance=AsyncMock(return_value=Decimal(4)))
        ctx, http = _http({})
        http.request.return_value = HttpReply(503)
        ctx.explorer = AsyncMock(return_value=explorer)
        out = _run("crypto.balance", ctx, address=FOUNDATION, asset="native", in_usd=True).output
        self.assertEqual((out.balance, out.usd_total), (4.0, None))
        self.assertIn("CoinGecko", out.usd_error)  # the balance stays, the USD — why not


class MatchAddressTest(unittest.TestCase):
    ROWS = [
        {"Кошелёк": "TQ8bZmQp1111111111111111111x9Kd"},
        {"Кошелёк": "TQ8bAAAA2222222222222222222x9Kd"},
        {"Кошелёк": "0xAbCdEf0000000000000000000000000000001234"},
    ]

    def test_cut_and_tail(self) -> None:
        one = _run("crypto.match_address", MagicMock(), value="TQ8bZ…x9Kd", items=self.ROWS, field="Кошелёк")
        self.assertEqual((one.port, one.output.position), ("found", 1))
        many = _run("crypto.match_address", MagicMock(), value="TQ8b...x9Kd", items=self.ROWS, field="Кошелёк")
        self.assertEqual((many.port, many.output.count), ("many", 2))
        hexed = _run("crypto.match_address", MagicMock(), value="0xabcd*1234", items=self.ROWS, field="Кошелёк")
        self.assertEqual(hexed.output.address, self.ROWS[2]["Кошелёк"])  # hex — without case
        none = _run("crypto.match_address", MagicMock(), value="zzzz", items=self.ROWS, field="Кошелёк")
        self.assertEqual(none.port, "not_found")
        with self.assertRaises(FatalError):
            _run("crypto.match_address", MagicMock(), value="x9K", items=self.ROWS, field="Кошелёк")

    def test_ton_in_extract(self) -> None:
        block = REGISTRY.get("data.extract", 2)
        settings = block.parse_settings({"value": f"на {FOUNDATION}, и всё", "kind": "wallet"})
        self.assertEqual(asyncio.run(block.run(settings, None)).output.all, [FOUNDATION])


if __name__ == "__main__":
    unittest.main()
