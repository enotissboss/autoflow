"""Blocks of stage В (ТЗ «блоки редактора»): sheets, data, several conditions, stop, AI fields.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

try:  # without .env the real settings do not load; the blocks do not need them here
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.ai.extract import parse_fields  # noqa: E402
from allautimize.application.blocks.base import STOP_PORT, FatalError  # noqa: E402
from allautimize.application.blocks.conditions.all_any import AllAny  # noqa: E402
from allautimize.application.blocks.data.calculate import Calculate, RandomValue  # noqa: E402
from allautimize.application.blocks.data.dates import DateTimeBlock  # noqa: E402
from allautimize.application.blocks.data.texts import (  # noqa: E402
    ExtractFromText,
    SplitText,
    TransformText,
)
from allautimize.application.blocks.flow.stop import Stop  # noqa: E402
from allautimize.application.blocks.google_sheets.a1 import column_index, column_letter  # noqa: E402
from allautimize.application.blocks.google_sheets.find_row import FindRow  # noqa: E402
from allautimize.application.blocks.google_sheets.update_row import (  # noqa: E402
    DeleteRow,
    UpdateRow,
    WriteCell,
)

_SHEET = {"credential_id": "00000000-0000-4000-8000-000000000001", "spreadsheet": "a" * 44}
_TABLE = [["Имя", "Телефон", "Статус"], ["Анна", "+7900", "новая"], ["Борис", "+7911", ""]]


class FakeSheets:
    def __init__(self) -> None:
        self.writes: list[tuple[str, list[list[str]]]] = []
        self.deleted: list[tuple[str, int]] = []

    async def read_range(self, spreadsheet_id: str, range_: str) -> list[list[str]]:
        return _TABLE[:1] if range_.endswith("1:1") else _TABLE

    async def update_values(self, spreadsheet_id: str, range_: str, values: list[list[str]]) -> str:
        self.writes.append((range_, values))
        return range_

    async def delete_row(self, spreadsheet_id: str, sheet: str, row_number: int) -> None:
        self.deleted.append((sheet, row_number))


async def call(block: Any, sheets: FakeSheets, **settings: Any) -> Any:
    return await block.call(sheets, block.parse_settings({**_SHEET, **settings}))


async def run(block: Any, **settings: Any) -> Any:
    return await block.run(block.parse_settings(settings), MagicMock())


class SheetsTest(unittest.IsolatedAsyncioTestCase):
    async def test_find_row_by_header(self) -> None:
        result = await call(FindRow(), FakeSheets(), column="телефон", value=" +7911 ")
        self.assertEqual(result.port, "found")
        self.assertEqual(result.output.row_number, 3)
        self.assertEqual(result.output.row, {"Имя": "Борис", "Телефон": "+7911", "Статус": ""})
        missing = await call(FindRow(), FakeSheets(), column="B", value="нет такого")
        self.assertEqual(missing.port, "not_found")
        with self.assertRaises(FatalError):
            await call(FindRow(), FakeSheets(), column="Почта", value="x")

    async def test_update_write_delete(self) -> None:
        sheets = FakeSheets()
        result = await call(
            UpdateRow(), sheets, sheet="Заявки", row_number="3", cells=["Статус = готово", "A = Б."]
        )
        self.assertEqual(result.output.updated, 2)
        self.assertEqual(sheets.writes, [("'Заявки'!C3", [["готово"]]), ("'Заявки'!A3", [["Б."]])])
        with self.assertRaises(FatalError):
            await call(UpdateRow(), sheets, row_number="x", cells=["A = 1"])
        await call(WriteCell(), sheets, address="Итоги!B2", value="10")
        self.assertEqual(sheets.writes[-1], ("Итоги!B2", [["10"]]))
        await call(DeleteRow(), sheets, row_number="4")
        self.assertEqual(sheets.deleted, [("", 4)])

    def test_a1(self) -> None:
        self.assertEqual([column_letter(i) for i in (0, 25, 26, 701)], ["A", "Z", "AA", "ZZ"])
        self.assertEqual(column_index("ab", []), 27)


class DataTest(unittest.IsolatedAsyncioTestCase):
    async def test_calculate(self) -> None:
        out = (await run(Calculate(), a="1 200,50", operation="mul", b="1,2")).output
        self.assertEqual((out.result, out.text), (1440.6, "1440,6"))
        self.assertEqual((await run(Calculate(), a=200, operation="percent", b=15)).output.text, "30")
        with self.assertRaises(FatalError):
            await run(Calculate(), a="1", operation="div", b="0")

    async def test_texts(self) -> None:
        out = await run(TransformText(), value="Привет, мир", action="replace", find="мир", replace_with="всем")
        self.assertEqual(out.output.text, "Привет, всем")
        parts = (await run(SplitText(), value="a, b,, c")).output
        self.assertEqual((parts.count, parts.part_2, parts.part_4), (3, "b", ""))
        phone = (await run(ExtractFromText(), value="звоните 8 (900) 123-45-67", kind="phone")).output
        self.assertEqual(phone.value, "+79001234567")
        email = (await run(ExtractFromText(), value="почта: a.b@mail.ru.", kind="email")).output
        self.assertEqual(email.value, "a.b@mail.ru")
        number = (await run(ExtractFromText(), value="итого 1 250 руб", kind="number")).output
        self.assertEqual(number.value, "1250")

    async def test_dates(self) -> None:
        block = DateTimeBlock(now=lambda: datetime(2026, 10, 23, 11, 5, tzinfo=UTC))
        now = (await run(block)).output
        self.assertEqual((now.date, now.time, now.weekday), ("23.10.2026", "14:05", 5))
        later = (await run(block, action="shift", amount="2", unit="days")).output
        self.assertEqual(later.date, "25.10.2026")
        diff = (await run(block, action="diff", date="20.10.2026", date_to="23.10.2026", unit="days")).output
        self.assertEqual(diff.difference, 3)
        with self.assertRaises(FatalError):
            await run(block, action="shift", date="вчера")

    async def test_random(self) -> None:
        self.assertIn((await run(RandomValue(), mode="choice", options=["а", "б"])).output.value, {"а", "б"})
        value = int((await run(RandomValue(), minimum="5", maximum="5")).output.value)
        self.assertEqual(value, 5)


class FlowTest(unittest.IsolatedAsyncioTestCase):
    def test_all_any(self) -> None:
        block = AllAny()
        checks = [
            {"value": "SOS", "operator": "contains", "expected": "sos"},
            {"value": "1500", "operator": "num_gt", "expected": "1000"},
        ]
        self.assertEqual(block.decide(block.parse_settings({"checks": checks})).port, "true")
        checks[1]["expected"] = "2000"
        self.assertEqual(block.decide(block.parse_settings({"checks": checks})).port, "false")
        settings = block.parse_settings({"mode": "any", "checks": checks})
        self.assertEqual(block.decide(settings).port, "true")

    async def test_stop(self) -> None:
        self.assertEqual((await run(Stop(), message="готово")).port, STOP_PORT)
        with self.assertRaises(FatalError) as error:
            await run(Stop(), status="error", message="нет данных")
        self.assertEqual(error.exception.message, "нет данных")

    def test_ai_fields(self) -> None:
        answer = '```json\n{"имя": "Анна", "Телефон": "+7900"}\n```'
        self.assertEqual(
            parse_fields(answer, ["Имя", "Телефон", "Сумма"]),
            {"Имя": "Анна", "Телефон": "+7900", "Сумма": ""},
        )
        with self.assertRaises(FatalError):
            parse_fields("не знаю", ["Имя"])


if __name__ == "__main__":
    unittest.main()
