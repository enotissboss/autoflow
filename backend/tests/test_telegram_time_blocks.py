"""Blocks of stage Г (ТЗ «блоки редактора»): message actions, «Регулярно», «Реакция», «Пауза».

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; the blocks do not need them here
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError, TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.flow.pause import Pause  # noqa: E402
from allautimize.application.blocks.schedule.interval import IntervalSchedule  # noqa: E402
from allautimize.application.blocks.telegram.manage import (  # noqa: E402
    DeleteMessage,
    EditMessage,
    ForwardMessage,
    SetReaction,
)
from allautimize.application.blocks.telegram.reaction_received import (  # noqa: E402
    ReactionReceived,
)

_CRED = "00000000-0000-4000-8000-000000000001"
_MSK = timedelta(hours=3)


async def call(block: Any, bot: Any, **settings: Any) -> Any:
    return await block.call(bot, block.parse_settings({"credential_id": _CRED, **settings}), MagicMock())


class MessageActionsTest(unittest.IsolatedAsyncioTestCase):
    async def test_calls(self) -> None:
        bot = MagicMock(
            edit_message_text=AsyncMock(),
            delete_message=AsyncMock(),
            set_reaction=AsyncMock(),
            copy_message=AsyncMock(return_value=77),
        )
        await call(EditMessage(), bot, chat_id="-100", message_id="5", text="Принято ✅")
        bot.edit_message_text.assert_awaited_once_with(-100, 5, "Принято ✅")
        await call(DeleteMessage(), bot, chat_id="@channel", message_id="6")
        bot.delete_message.assert_awaited_once_with("@channel", 6)
        await call(SetReaction(), bot, chat_id="1", message_id="7", emoji=" 👀 ")
        bot.set_reaction.assert_awaited_once_with(1, 7, "👀")
        out = await call(ForwardMessage(), bot, chat_id="1", message_id="8", to_chat_id="-200")
        bot.copy_message.assert_awaited_once_with(-200, 1, 8)
        self.assertEqual(out.output.message_id, 77)
        with self.assertRaises(FatalError):
            await call(DeleteMessage(), bot, chat_id="1", message_id="abc")


class IntervalTest(unittest.TestCase):
    def settings(self, **extra: Any) -> Any:
        return IntervalSchedule().parse_settings(extra)

    def test_every_15_minutes_from_midnight(self) -> None:
        block = IntervalSchedule()
        after = datetime(2026, 10, 23, 10, 7, tzinfo=UTC) - _MSK  # 10:07 in Moscow
        moment = block.next_fire_at(self.settings(every=15), after)
        self.assertEqual(moment.strftime("%H:%M"), "10:15")

    def test_not_more_often_than_5_minutes(self) -> None:
        after = datetime(2026, 10, 23, 10, 1, tzinfo=UTC) - _MSK
        moment = IntervalSchedule().next_fire_at(self.settings(every=1), after)
        self.assertEqual(moment.strftime("%H:%M"), "10:05")

    def test_working_hours(self) -> None:
        settings = self.settings(every=1, unit="hours", work_hours_only=True)
        friday_evening = datetime(2026, 10, 23, 18, 30, tzinfo=UTC) - _MSK
        moment = IntervalSchedule().next_fire_at(settings, friday_evening)
        self.assertEqual(moment.strftime("%a %H:%M"), "Mon 09:00")
        event = TriggerEvent(TriggerKind.SCHEDULE, {"scheduled_at": friday_evening.isoformat()})
        self.assertIsNone(IntervalSchedule().matches(settings, event))


def _reaction(chat_id: int, *emojis: str) -> TriggerEvent:
    payload = {
        "chat": {"id": chat_id, "type": "group"},
        "message_id": 9,
        "user": {"id": 5, "first_name": "Анна"},
        "date": 1,
        "old_reaction": [],
        "new_reaction": [{"type": "emoji", "emoji": e} for e in emojis],
    }
    return TriggerEvent(TriggerKind.TELEGRAM_REACTION, payload)


class ReactionTriggerTest(unittest.TestCase):
    def test_matches(self) -> None:
        block = ReactionReceived()
        settings = block.parse_settings({"credential_id": _CRED, "emojis": ["👍"], "exclude_chat_ids": [3]})
        out = block.matches(settings, _reaction(1, "👍"))
        assert out is not None
        self.assertEqual((out.emoji, out.message_id, out.chat_id, out.user.id), ("👍", 9, 1, 5))
        self.assertIsNone(block.matches(settings, _reaction(1, "👎")))
        self.assertIsNone(block.matches(settings, _reaction(1)))  # the reaction was removed
        self.assertIsNone(block.matches(settings, _reaction(3, "👍")))


class PauseTest(unittest.IsolatedAsyncioTestCase):
    async def test_minutes_and_until(self) -> None:
        now = datetime(2026, 10, 23, 7, 0, tzinfo=UTC)  # 10:00 in Moscow
        block = Pause(now=lambda: now)
        wait = await block.wait_for(block.parse_settings({"minutes": 30}), MagicMock())
        self.assertEqual((wait.kind, wait.credential_id, wait.timeout), (TriggerKind.TIMER, None, timedelta(minutes=30)))
        tomorrow = block.delay(block.parse_settings({"mode": "until", "until": "09:00"}))
        self.assertEqual(tomorrow, timedelta(hours=23))
        self.assertEqual(block.on_timeout(block.parse_settings({})).port, "default")


if __name__ == "__main__":
    unittest.main()
