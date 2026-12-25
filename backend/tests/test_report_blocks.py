"""Контроль отчётов: «Сообщения чата за период», «Найти по ключевым словам», «Дата в тексте», шаблон control001.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import json
import sys
import types
import unittest
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from telethon.tl import types as tl  # noqa: E402

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.conditions.date_in_text import DateInText  # noqa: E402
from allautimize.application.blocks.data import keywords as keywords_module  # noqa: E402
from allautimize.application.blocks.data.keywords import FindKeywords  # noqa: E402
from allautimize.application.blocks.data.textmatch import (  # noqa: E402
    has_date,
    keyword_sets,
    normalize,
    target_day,
)
from allautimize.application.blocks.graph import GraphValidator  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.history import ReadHistory  # noqa: E402
from allautimize.application.blocks.telegram.manage import SetReaction  # noqa: E402
from allautimize.application.clients.telegram_user import TelegramUserClient  # noqa: E402
from allautimize.application.models.app.graph import Graph  # noqa: E402

_CRED = "11111111-1111-1111-1111-111111111111"
_TEMPLATE = Path(__file__).resolve().parents[2] / "docs" / "templates" / "control001.json"
_YESTERDAY = date(2026, 10, 25)
_NOW = datetime(2026, 10, 26, 7, 0, tzinfo=UTC)  # 10:00 по Москве


def _template() -> dict[str, Any]:
    graph: dict[str, Any] = json.loads(_TEMPLATE.read_text(encoding="utf-8"))
    return graph


def _rules() -> list[dict[str, Any]]:
    node = next(n for n in _template()["nodes"] if n["type"] == "data.find_keywords")
    rules: list[dict[str, Any]] = node["settings"]["rules"]
    return rules


#: Отчёты за вчера в форматах, которые разбирает control001 Авроры.
_REPORTS = {
    "КБ Время сделки": "Время сделки: 25.10\n6 этаж — в очереди 4 мин, в кассе 7 мин",
    "Время сделки ОБМ": "Время сделки ОБМ 25 октября\nОжидание 3 мин\nКасса-отправка 5 мин",
    "Ошибки в заводках": "ОШИБКИ В ЗАВОДКАХ 25.10.26\nВсего клиентов: 120",
    "АР": "Время сделки: 25.10.2026\nГород: Москва\nВсего клиентов 80",
    "Новосибирск": "Новосибирск 25.10\nВремя сделки обменник 6 мин\nВремя сделки КБ 9 мин",
    "Краснодар": "Краснодар / ОБМ 25.10\nВсего клиентов: 40",
    "Анализ по бирже": "Анализ по бирже 25.10\nФокус очередь: 12",
}


def _messages(names: list[str]) -> list[dict[str, Any]]:
    return [
        {"message_id": 100 + i, "text": _REPORTS[name], "chat": {"id": -100}}
        for i, name in enumerate(names)
    ]


class TextMatchTest(unittest.TestCase):
    def test_normalize_and_sets(self) -> None:
        self.assertEqual(normalize("Время сделки — ОБМ/Касса-отправка Ёлка"), "время сделки обм касса отправка елка")
        self.assertEqual(len(keyword_sets("а, б; в, г\nд")), 3)

    def test_date_ways(self) -> None:
        for text in ("за 25.10", "25.10.26", "25.10.2026 итог", "25 октября", "отчёт 25 октябрь"):
            self.assertTrue(has_date(text, _YESTERDAY), text)
        self.assertTrue(has_date("02 сентября", date(2026, 9, 2)))
        self.assertTrue(has_date("2 сентября", date(2026, 9, 2)))
        self.assertFalse(has_date("15.10", date(2026, 10, 5)))
        self.assertFalse(has_date("125.10", _YESTERDAY))

    def test_target_day(self) -> None:
        self.assertEqual(target_day("yesterday", "", 3, _NOW), _YESTERDAY)
        late = datetime(2026, 10, 25, 22, 30, tzinfo=UTC)  # уже 26.10 в Москве
        self.assertEqual(target_day("today", "", 3, late), date(2026, 10, 26))
        self.assertEqual(target_day("custom", "25.10.2026", 3), _YESTERDAY)
        with self.assertRaises(FatalError):
            target_day("custom", "вчера", 3)


class FindKeywordsTest(unittest.IsolatedAsyncioTestCase):
    async def _run(self, messages: list[dict[str, Any]]) -> Any:
        block = FindKeywords()
        settings = block.parse_settings(
            {"items": messages, "rules": _rules(), "date": "yesterday", "utc_offset": 3}
        )
        with patch.object(keywords_module, "target_day", lambda *a: _YESTERDAY):
            return await block.run(settings, MagicMock())

    async def test_all_reports_of_control001(self) -> None:
        result = await self._run(_messages(list(_REPORTS)))
        self.assertEqual(result.port, "all")
        self.assertTrue(result.output.all_found)
        self.assertEqual(sorted(result.output.found_names), sorted(_REPORTS))
        self.assertEqual(len(result.output.message_ids), 7)
        self.assertEqual(result.output.date, "25.10.2026")

    async def test_missing_reports_and_optional(self) -> None:
        names = [n for n in _REPORTS if n not in ("Краснодар", "АР", "Анализ по бирже")]
        result = await self._run(_messages(names))
        self.assertEqual(result.port, "missing")
        self.assertEqual(result.output.missing, ["АР", "Краснодар"])  # «Анализ» необязательный
        self.assertEqual(result.output.missing_text, "АР, Краснодар")

    async def test_report_of_another_day_does_not_count(self) -> None:
        old = [{"message_id": 1, "text": _REPORTS["Краснодар"].replace("25.10", "24.10")}]
        result = await self._run(old)
        self.assertNotIn("Краснодар", result.output.found_names)

    async def test_plain_texts_and_items_without_text(self) -> None:
        block = FindKeywords()
        settings = block.parse_settings(
            {"items": ["счёт оплачен", {"photo": 1}], "field": "", "rules": [{"name": "Оплата", "keywords": "оплачен"}]}
        )
        result = await block.run(settings, MagicMock())
        self.assertEqual(result.output.found_names, ["Оплата"])
        settings = block.parse_settings(
            {"items": [{"photo": 1}], "rules": [{"name": "Оплата", "keywords": "оплачен"}]}
        )
        self.assertEqual((await block.run(settings, MagicMock())).output.missing, ["Оплата"])


class DateInTextTest(unittest.TestCase):
    def test_yes_and_no(self) -> None:
        block = DateInText()
        with patch("allautimize.application.blocks.conditions.date_in_text.target_day", lambda *a: _YESTERDAY):
            yes = block.decide(block.parse_settings({"text": "Отчёт за 25 октября"}))
            no = block.decide(block.parse_settings({"text": "Отчёт за 24.10"}))
        self.assertEqual((yes.port, yes.output.date), ("true", "25.10.2026"))
        self.assertEqual(no.port, "false")


class HistoryAndReactionsTest(unittest.IsolatedAsyncioTestCase):
    async def test_read_history_filters_and_parses(self) -> None:
        bot = MagicMock()
        bot.history = AsyncMock(
            return_value=[
                {"message_id": 2, "date": 1793000000, "chat": {"id": -100, "type": "supergroup"}, "text": "отчёт"},
                {"message_id": 1, "date": 1792990000, "chat": {"id": -100, "type": "supergroup"}, "text": ""},
            ]
        )
        ctx = MagicMock(telegram=AsyncMock(return_value=bot))
        block = ReadHistory()
        settings = block.parse_settings({"credential_id": _CRED, "chat": "-100123", "hours": 2})
        result = await block.run(settings, ctx)
        self.assertEqual(bot.history.await_args.args[0], -100123)
        self.assertEqual((result.output.count, result.output.messages[0].message_id), (1, 2))
        settings = block.parse_settings({"credential_id": _CRED, "chat": "Время сделки 2.0"})
        await block.run(settings, ctx)
        self.assertEqual(bot.history.await_args.args[0], "Время сделки 2.0")

    async def test_reaction_on_several_messages_skips_failures(self) -> None:
        calls: list[int] = []

        async def react(chat: Any, message_id: int, emoji: str) -> None:
            calls.append(message_id)
            if message_id == 2:
                raise FatalError("удалено")

        bot = MagicMock(set_reaction=react)
        block = SetReaction()
        settings = block.parse_settings({"credential_id": _CRED, "chat_id": "-100", "message_ids": [1, 2, 3]})
        result = await block.run(settings, MagicMock(telegram=AsyncMock(return_value=bot)))
        self.assertEqual((calls, result.output.message_id), ([1, 2, 3], 1))
        empty = block.parse_settings({"credential_id": _CRED, "chat_id": "-100", "message_ids": []})
        self.assertEqual((await block.run(empty, MagicMock(telegram=AsyncMock(return_value=bot)))).output.message_id, 0)

    async def test_account_history_stops_at_period_and_finds_chat_by_title(self) -> None:
        chat = tl.Channel(id=55, title="Время сделки 2.0", photo=tl.ChatPhotoEmpty(), date=None, megagroup=True)
        now = datetime.now(UTC)

        def message(mid: int, hours_ago: int) -> Any:
            return types.SimpleNamespace(
                id=mid, date=now - timedelta(hours=hours_ago), message=f"m{mid}", photo=None,
                reply_to_msg_id=None, action=None, sender=None,
            )

        async def dialogs():  # type: ignore[no-untyped-def]
            yield types.SimpleNamespace(name="Другой", entity=object())
            yield types.SimpleNamespace(name="время  сделки 2.0", entity=chat)

        async def history(entity: Any, limit: int, **_: Any):  # type: ignore[no-untyped-def]
            for m in (message(3, 1), message(2, 10), message(1, 50)):
                yield m

        client = MagicMock()
        client.iter_dialogs = dialogs
        client.iter_messages = history
        client.get_entity = AsyncMock(return_value=chat)
        found = await TelegramUserClient(MagicMock()).history(client, "Время сделки 2.0", now - timedelta(hours=48), 100)
        self.assertEqual([m["message_id"] for m in found], [3, 2])
        self.assertEqual(found[0]["text"], "m3")
        client.iter_dialogs = lambda: dialogs_empty()

        async def dialogs_empty():  # type: ignore[no-untyped-def]
            if False:
                yield None

        with self.assertRaises(FatalError):
            await TelegramUserClient(MagicMock()).history(client, "Нет такого", now, 10)


class Control001TemplateTest(unittest.TestCase):
    def test_template_is_valid_with_an_account(self) -> None:
        graph = _template()
        for node in graph["nodes"]:
            if node["type"].startswith("telegram."):
                node["settings"]["credential_id"] = _CRED
        issues = GraphValidator(default_registry()).validate_graph(Graph.model_validate(graph))
        self.assertEqual([(i.type, i.msg) for i in issues], [])


if __name__ == "__main__":
    unittest.main()
