"""«Яндекс.Метрика: отчёт» (TZ-aurora, этап 10): запрос Reporting API по каждому счётчику, сумма и
разбивка «120 (30+60+20+10)», строки с группировками, периоды.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import json
import sys
import types
import unittest
import uuid
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError, HttpReply  # noqa: E402
from allautimize.application.blocks.metrika import report  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402

BLOCK = default_registry().get("metrika.report", 1)
CREDENTIAL = {"token": "t", "counter_id": "111"}


class FakeHttp:
    """Answers of the Reporting API by counter; records the requests."""

    def __init__(self, answers: dict[str, Any], status: int = 200) -> None:
        self.answers = answers
        self.status = status
        self.requests: list[dict[str, Any]] = []

    async def request(self, method: str, url: str, **kwargs: Any) -> HttpReply:
        params = dict(kwargs.get("params") or [])
        self.requests.append({"method": method, "url": url, **params})
        body = json.dumps(self.answers.get(params["ids"], {})).encode()
        return HttpReply(status=self.status, headers={}, content=body)


def _run(http: FakeHttp, **settings: Any) -> Any:
    parsed = BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), **settings})
    return asyncio.run(BLOCK.call(http, CREDENTIAL, parsed))


class ReportTest(unittest.TestCase):
    def test_counter_of_the_credential(self) -> None:
        http = FakeHttp({"111": {"totals": [42], "data": []}})
        output = _run(http).output
        self.assertEqual((output.total, output.summary), (42.0, "42"))
        request = http.requests[0]
        self.assertEqual((request["method"], request["metrics"]), ("GET", "ym:s:visits"))
        self.assertTrue(request["url"].endswith("/stat/v1/data"))
        self.assertEqual(request["date1"], request["date2"])  # yesterday

    def test_sum_and_breakdown(self) -> None:
        http = FakeHttp(
            {
                "1": {"totals": [30, 3]},
                "2": {"totals": [60, 6]},
                "3": {"totals": [20, 2]},
                "4": {"totals": [10.5, 1]},
            }
        )
        output = _run(
            http,
            counters="1, 2;3 4",
            metrics="ym:s:visits, ym:s:users",
            filters="ym:s:lastTrafficSource=='direct'",
            period="month",
        ).output
        self.assertEqual(output.totals, {"visits": 120.5, "users": 12.0})
        self.assertEqual(output.summary, "120,5 (30+60+20+10,5)")
        self.assertEqual(output.by_counter[1], {"counter": 2, "visits": 60.0, "users": 6.0})
        self.assertEqual(http.requests[0]["filters"], "ym:s:lastTrafficSource=='direct'")
        self.assertTrue(http.requests[0]["date1"].endswith("-01"))

    def test_rows_with_groupings(self) -> None:
        answer = {
            "totals": [9],
            "data": [
                {"dimensions": [{"name": "Прямые заходы", "id": "direct"}], "metrics": [7]},
                {"dimensions": [{"name": "Переходы по ссылкам", "id": "referral"}], "metrics": [2]},
            ],
        }
        output = _run(FakeHttp({"111": answer}), dimensions="ym:s:lastTrafficSource").output
        self.assertEqual(
            output.rows[0], {"counter": 111, "lastTrafficSource": "Прямые заходы", "visits": 7.0}
        )
        self.assertEqual(len(output.rows), 2)

    def test_errors(self) -> None:
        with self.assertRaises(FatalError):
            _run(FakeHttp({}, status=403))
        with self.assertRaises(FatalError):
            _run(FakeHttp({}), counters="сайт1")
        with self.assertRaises(FatalError):
            _run(FakeHttp({}), counters=",".join(str(i) for i in range(21)))

    def test_names_are_checked(self) -> None:
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "metrics": "визиты"})
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "period": "range"})


class PeriodTest(unittest.TestCase):
    def _period(self, **settings: Any) -> tuple[date, date]:
        parsed = BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), **settings})
        return report._period(parsed)

    def test_periods(self) -> None:
        today = datetime.now(ZoneInfo("Europe/Moscow")).date()
        self.assertEqual(self._period(period="today"), (today, today))
        self.assertEqual(self._period(period="last_7"), (today - timedelta(days=6), today))
        self.assertEqual(
            self._period(period="range", date_from="01.10.2026", date_to="05.10.2026"),
            (date(2026, 10, 1), date(2026, 10, 5)),
        )
        with self.assertRaises(FatalError):
            self._period(period="range", date_from="05.10.2026", date_to="01.10.2026")

    def test_month_starts_on_the_first(self) -> None:
        fixed = datetime(2026, 10, 29, 12, 0, tzinfo=ZoneInfo("Europe/Moscow"))
        with patch.object(report, "datetime", wraps=datetime) as clock:
            clock.now.return_value = fixed
            self.assertEqual(self._period(period="month"), (date(2026, 10, 1), date(2026, 10, 29)))


if __name__ == "__main__":
    unittest.main()
