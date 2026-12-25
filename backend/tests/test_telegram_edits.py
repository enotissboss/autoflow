"""Изменённые сообщения (TZ-aurora, этап 4): правки бота и аккаунта, «Какие события: изменения»
у триггера v3; старые версии, ожидания и прежние настройки правок не получают.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import itertools
import sys
import types
import unittest
import uuid
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.message_received import IS_EDIT  # noqa: E402
from allautimize.application.clients.bot import ALLOWED_UPDATES, TelegramUpdate  # noqa: E402
from allautimize.application.clients.telegram_user import TelegramAccounts  # noqa: E402
from allautimize.application.executor.workers.telegram_listener import TelegramListener  # noqa: E402

REGISTRY = default_registry()
CHAT = {"id": -1001234567890, "type": "supergroup", "title": "Сделки Abcex"}
AUTHOR = {"id": 42, "is_bot": False, "first_name": "Аня", "username": "anya"}


def _message(text: str = "Сумма: 120 000 RUB", **extra: Any) -> dict[str, Any]:
    return {"message_id": 10, "date": 1_761_550_000, "chat": CHAT, "from": AUTHOR, "caption": text, **extra}


def _edit_event(**extra: Any) -> TriggerEvent:
    return TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, {**_message(**extra), IS_EDIT: True})


def _settings(block: Any, **values: Any) -> Any:
    return block.parse_settings({"credential_id": str(uuid.uuid4()), **values})


class TriggerTest(unittest.TestCase):
    V3 = REGISTRY.get("telegram.message_received", 3)

    def test_edits_only_where_asked(self) -> None:
        message = TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, _message())
        cases = {
            "all": (True, False),
            "messages": (True, False),
            "pinned": (False, False),
            "edits": (False, True),
            "messages_and_edits": (True, True),
        }
        for events, (on_message, on_edit) in cases.items():
            with self.subTest(events=events):
                settings = _settings(self.V3, events=events)
                self.assertEqual(self.V3.matches(settings, message) is not None, on_message)
                self.assertEqual(self.V3.matches(settings, _edit_event()) is not None, on_edit)

    def test_edit_output(self) -> None:
        output = self.V3.matches(_settings(self.V3, events="edits"), _edit_event())
        self.assertTrue(output.message.is_edit)
        self.assertEqual(output.text, "Сумма: 120 000 RUB")

    def test_pins_are_not_edits(self) -> None:
        pin = TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, _message(pinned_message=_message()))
        self.assertIsNone(self.V3.matches(_settings(self.V3, events="messages_and_edits"), pin))
        self.assertIsNotNone(self.V3.matches(_settings(self.V3, events="pinned"), pin))

    def test_old_versions_ignore_edits(self) -> None:
        v1 = REGISTRY.get("telegram.message_received", 1)
        v2 = REGISTRY.get("telegram.message_received", 2)
        self.assertIsNone(v1.matches(_settings(v1, only_text=False), _edit_event()))
        self.assertIsNone(v2.matches(_settings(v2), _edit_event()))


class BotTest(unittest.TestCase):
    def test_bot_asks_for_edits(self) -> None:
        self.assertIn("edited_message", ALLOWED_UPDATES)


class ListenerTest(unittest.IsolatedAsyncioTestCase):
    async def test_edit_goes_to_triggers_not_to_waits(self) -> None:
        trigger = MagicMock(kind=TriggerKind.TELEGRAM_MESSAGE, automation_id=uuid.uuid4(), version=1)
        trigger.block.matches = MagicMock(return_value=None)
        update = TelegramUpdate(update_id=5, message=None, edited=_message())
        await TelegramListener._handle(AsyncMock(), uuid.uuid4(), update, [trigger])
        event = trigger.block.matches.call_args.args[1]
        self.assertTrue(event.payload[IS_EDIT])
        resolver = MagicMock(resolve=AsyncMock())
        waits = [MagicMock()]
        self.assertEqual(await TelegramListener._resolve_waits(resolver, update, waits), waits)
        resolver.resolve.assert_not_awaited()


class AccountTest(unittest.IsolatedAsyncioTestCase):
    def _accounts(self) -> tuple[TelegramAccounts, Any]:
        accounts = TelegramAccounts.__new__(TelegramAccounts)
        accounts._ids = itertools.count(1)
        account = MagicMock(queue=asyncio.Queue())
        return accounts, account

    def _event(self, edit_date: datetime | None) -> Any:
        message = types.SimpleNamespace(id=10, edit_date=edit_date)
        return MagicMock(message=message, get_chat=AsyncMock(), get_sender=AsyncMock())

    async def test_edit_with_its_date(self) -> None:
        accounts, account = self._accounts()
        stamp = datetime(2026, 10, 29, 12, 0, tzinfo=UTC)
        with patch(
            "allautimize.application.clients.telegram_user.message_payload",
            return_value={"message_id": 10, "date": 1, "chat": {"id": -100}},
        ):
            await accounts._on_edit(account, self._event(stamp))
        update = account.queue.get_nowait()
        self.assertIsNone(update.message)
        self.assertEqual(update.edited["edit_date"], int(stamp.timestamp()))
        self.assertEqual(update.dedup, f"e-100_10_{int(stamp.timestamp())}")

    async def test_reaction_without_edit_is_skipped(self) -> None:
        accounts, account = self._accounts()
        await accounts._on_edit(account, self._event(None))
        self.assertTrue(account.queue.empty())


if __name__ == "__main__":
    unittest.main()
