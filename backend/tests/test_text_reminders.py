"""Текст, повторы, длинные сообщения (TZ-controls, этап 6): «Найти в тексте» v2, напоминания
блоков ожидания, деление сообщений длиннее 4096 символов.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import sys
import types
import unittest
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError, TriggerKind, WaitFor  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.send_message import split_text  # noqa: E402
from allautimize.application.executor.engine import Engine  # noqa: E402

REGISTRY = default_registry()
BOT = str(uuid4())
SUMMARY = "Сводка за 27.10\nК2: 1 200,50 USDT\nК3: 300 USDT\nкошелёк TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"


def _extract(**settings: Any) -> Any:
    block = REGISTRY.get("data.extract", 2)
    return asyncio.run(block.run(block.parse_settings(settings), MagicMock())).output


class ExtractV2Test(unittest.TestCase):
    def test_named_groups_are_fields(self) -> None:
        out = _extract(
            value=SUMMARY,
            kind="regex",
            pattern=r"^К(?P<n>\d):\s*(?P<sum>[\d ,]+?)\s+USDT",
            group="sum",
        )
        self.assertEqual(out.all, ["1 200,50", "300"])
        self.assertEqual(out.fields, {"n": "2", "sum": "1 200,50"})
        self.assertEqual((out.count, out.matches[1].groups), (2, ["3", "300"]))

    def test_group_by_number_and_errors(self) -> None:
        out = _extract(value=SUMMARY, kind="regex", pattern=r"к(\d):", group="1")
        self.assertEqual(out.all, ["2", "3"])  # without case by default
        with self.assertRaises(FatalError):
            _extract(value=SUMMARY, kind="regex", pattern=r"к(\d):", group="2")
        with self.assertRaises(FatalError):
            _extract(value=SUMMARY, kind="regex", pattern=r"(?P<a>x)", group="b")
        with self.assertRaises(FatalError) as caught:
            _extract(value=SUMMARY, kind="regex", pattern=r"(unclosed")
        self.assertIn("Ошибка в выражении", caught.exception.message)
        with self.assertRaises(FatalError):
            _extract(value=SUMMARY, kind="regex", pattern="")

    def test_slow_expression_is_stopped(self) -> None:
        with patch("allautimize.application.blocks.data.regex.SEARCH_TIMEOUT", 1.5):
            with self.assertRaises(FatalError) as caught:
                _extract(value="a" * 40 + "!", kind="regex", pattern=r"(a+)+$")
        self.assertIn("не закончился", caught.exception.message)

    def test_ready_patterns(self) -> None:
        wallets = _extract(value=SUMMARY + " 0xdAC17F958D2ee523a2206206994597C13D831ec7 Tnope", kind="wallet")
        self.assertEqual(len(wallets.all), 2)
        numbers = _extract(value="1 200,5 и 7", kind="number")
        self.assertEqual(numbers.all, ["1200,5", "7"])

    def test_v1_stays(self) -> None:
        block = REGISTRY.get("data.extract", 1)
        out = asyncio.run(block.run(block.parse_settings({"value": "итого 1 200,5"}), None))
        self.assertEqual(out.output.model_dump(), {"found": True, "value": "1200,5", "all": ["1200,5"]})


class SplitTest(unittest.TestCase):
    def test_by_lines_words_and_emoji(self) -> None:
        report = "\n".join(f"строка {i}: " + "x" * 50 for i in range(200))
        parts = split_text(report)
        self.assertEqual(len(parts), 4)
        self.assertEqual("\n".join(parts), report)  # nothing lost
        self.assertTrue(all(len(p) <= 4096 for p in parts))
        self.assertEqual(split_text("коротко"), ["коротко"])
        self.assertTrue(all(len(p) * 2 <= 4096 for p in split_text("😀" * 5000)))
        self.assertTrue(all(len(p) <= 4096 for p in split_text("слово " * 2000)))
        self.assertEqual(len(split_text("y" * 9000)), 3)

    def test_long_message_goes_in_parts(self) -> None:
        bot = MagicMock(send_message=AsyncMock(side_effect=[1, 2, 3]))
        ctx = MagicMock(telegram=AsyncMock(return_value=bot))
        block = REGISTRY.get("telegram.send_message", 1)
        settings = block.parse_settings(
            {
                "credential_id": BOT,
                "chat_id": "-100",
                "text": "\n".join("x" * 100 for _ in range(100)),  # 10 099 characters
                "buttons": ["Ок"],
                "reply_to_message_id": "77",
            }
        )
        out = asyncio.run(block.run(settings, ctx)).output
        self.assertEqual((out.message_id, out.message_ids), (3, [1, 2, 3]))
        calls = bot.send_message.await_args_list
        self.assertEqual([c.args[2] for c in calls], [77, None, None])  # reply — the first
        self.assertEqual([bool(c.args[3]) for c in calls], [False, False, True])  # buttons — last


class RemindersTest(unittest.TestCase):
    def test_settings_and_wait_for(self) -> None:
        block = REGISTRY.get("telegram.wait_message", 1)
        with self.assertRaises(FatalError):
            block.parse_settings({"credential_id": BOT, "chat_id": "-1", "remind_times": 3})
        settings = block.parse_settings(
            {
                "credential_id": BOT,
                "chat_id": "-1",
                "reply_to_message_id": "5",
                "remind_times": 3,
                "remind_minutes": 10,
                "remind_text": "Кассир, ответьте",
            }
        )
        bot = MagicMock(send_message=AsyncMock(return_value=9))
        ctx = MagicMock(telegram=AsyncMock(return_value=bot))
        wait = asyncio.run(block.wait_for(settings, ctx))
        self.assertEqual((wait.remind_every, wait.remind_times), (timedelta(minutes=10), 3))
        asyncio.run(block.remind(settings, ctx))
        self.assertEqual(bot.send_message.await_args.args, (-1, "Кассир, ответьте", 5, None))
        plain = block.parse_settings({"credential_id": BOT, "chat_id": "-1"})
        self.assertIsNone(asyncio.run(block.wait_for(plain, ctx)).remind_every)

    def test_ask_buttons_asks_again(self) -> None:
        block = REGISTRY.get("telegram.ask_buttons", 1)
        settings = block.parse_settings(
            {
                "credential_id": BOT,
                "chat_id": "-1",
                "text": "Оплата пришла?",
                "buttons": ["Да", "Нет"],
                "wait_key": "run:n2",
                "remind_times": 2,
            }
        )
        bot = MagicMock(send_message=AsyncMock(return_value=1))
        ctx = MagicMock(telegram=AsyncMock(return_value=bot))
        asyncio.run(block.start(settings, ctx))
        asyncio.run(block.remind(settings, ctx))
        first, again = bot.send_message.await_args_list
        self.assertEqual(first.args, again.args)  # the same text and the same buttons

    def test_reaction_reminder_replies(self) -> None:
        block = REGISTRY.get("telegram.wait_reaction", 1)
        settings = block.parse_settings(
            {
                "credential_id": BOT,
                "chat_id": "-1",
                "message_id": "40",
                "remind_times": 1,
                "remind_text": "Поставьте реакцию",
            }
        )
        bot = MagicMock(send_message=AsyncMock(return_value=1))
        asyncio.run(block.remind(settings, MagicMock(telegram=AsyncMock(return_value=bot))))
        self.assertEqual(bot.send_message.await_args.args, (-1, "Поставьте реакцию", 40))

    def test_engine_schedules_reminders(self) -> None:
        start = datetime(2030, 1, 1, tzinfo=UTC)
        every = timedelta(minutes=10)
        wait = WaitFor(TriggerKind.TELEGRAM_MESSAGE, uuid4(), timedelta(hours=1), None, every, 3)
        self.assertEqual(
            Engine._checks(wait, start),
            {"next_check_at": start + every, "check_every_s": 600, "reminders_left": 3},
        )
        poll = WaitFor(TriggerKind.POLL, None, timedelta(hours=1), timedelta(minutes=5))
        self.assertEqual(Engine._checks(poll, start)["next_check_at"], start)
        self.assertEqual(Engine._checks(WaitFor(TriggerKind.TELEGRAM_MESSAGE, None, every), start), {})


if __name__ == "__main__":
    unittest.main()
