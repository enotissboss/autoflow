"""«Сообщения чата за период» v2 (TZ-aurora, этап 2): период «часы / с прошлой проверки / с даты по
дату», ветка ответов, авторы, тип сообщений, чтение аккаунтом до момента и в топике.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from telethon import types as tl  # noqa: E402

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.clients.telegram_user import TelegramUserClient  # noqa: E402

BLOCK = default_registry().get("telegram.read_history", 2)
CHAT = {"id": -1001234567890, "type": "supergroup", "title": "Выдачи"}
NOW = datetime.now(UTC)


def _user(uid: int, username: str = "") -> dict[str, Any]:
    return {"id": uid, "is_bot": False, "first_name": f"u{uid}", "username": username}


def _message(mid: int, author: dict[str, Any], reply: int = 0, thread: int = 0, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "message_id": mid,
        "date": int((NOW - timedelta(minutes=100 - mid)).timestamp()),
        "chat": CHAT,
        "from": author,
        "text": extra.pop("text", ""),
        **extra,
    }
    if reply:
        payload["reply_to_message"] = {"message_id": reply}
    if thread:
        payload["message_thread_id"] = thread
    return payload


ANYA, BORIS, BOT = _user(1, "Anya"), _user(2, "boris"), _user(3)
#: Newest first, as the account returns: a card 10, its branch and a stranger.
HISTORY = [
    _message(16, BORIS, text="не по делу"),
    _message(15, ANYA, reply=14, thread=10, video_note={"file_id": "vn", "duration": 9}),
    _message(14, BORIS, reply=11, thread=10, text="ок"),
    _message(13, BOT, reply=12, text="ответ на чужое"),
    _message(12, BORIS, text="другая карточка"),
    _message(11, ANYA, reply=10, photo=[{"file_id": "p", "width": 1, "height": 1}]),
    _message(10, BORIS, text="Карточка: выдача 70кк"),
]


class FakeAccount:
    """``TelegramClient`` of an account: records the call, returns :data:`HISTORY`."""

    def __init__(self, messages: list[dict[str, Any]] = HISTORY) -> None:
        self.messages = messages
        self.calls: list[tuple[Any, ...]] = []

    async def history(self, chat: Any, since: datetime, limit: int, until: Any = None, thread: int = 0) -> Any:
        self.calls.append((chat, since, limit, until, thread))
        return self.messages[:limit]


def _ctx(state: dict[str, Any] | None = None) -> MagicMock:
    ctx = MagicMock()
    ctx.load_state = AsyncMock(return_value=state)
    ctx.save_state = MagicMock()
    return ctx


async def _run(account: FakeAccount, ctx: MagicMock | None = None, **settings: Any) -> Any:
    parsed = BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "chat": "Выдачи", **settings})
    ctx = ctx or _ctx()
    ctx.telegram = AsyncMock(return_value=account)
    return (await BLOCK.run(parsed, ctx)).output


class PeriodTest(unittest.IsolatedAsyncioTestCase):
    async def test_hours(self) -> None:
        account = FakeAccount()
        output = await _run(account, hours=3)
        _, since, _, until, thread = account.calls[0]
        self.assertAlmostEqual((until - since).total_seconds(), 3 * 3600, delta=1)
        self.assertEqual(thread, 0)
        self.assertEqual(output.count, len(HISTORY))  # v2 keeps photos and video notes

    async def test_since_last_check(self) -> None:
        account, ctx = FakeAccount(), _ctx(None)
        first = await _run(account, ctx, period="since_last", hours=24)
        self.assertAlmostEqual((first.until - first.since).total_seconds(), 24 * 3600, delta=1)
        ctx.save_state.assert_called_once_with({"until": first.until.isoformat()})
        mark = NOW - timedelta(minutes=30)
        account, ctx = FakeAccount(), _ctx({"until": mark.isoformat()})
        second = await _run(account, ctx, period="since_last")
        self.assertEqual(second.since, mark)
        self.assertEqual(account.calls[0][3], second.until)  # the end is passed: no gap, no repeat

    async def test_other_periods_keep_no_state(self) -> None:
        ctx = _ctx()
        await _run(FakeAccount(), ctx, hours=1)
        ctx.save_state.assert_not_called()

    async def test_range_in_zone(self) -> None:
        account = FakeAccount()
        output = await _run(
            account, period="range", date_from="01.10.2026 09:00", date_to="01.10.2026 21:00"
        )
        self.assertEqual(output.since, datetime(2026, 10, 1, 6, 0, tzinfo=UTC))  # Moscow is UTC+3
        self.assertEqual(output.until, datetime(2026, 10, 1, 18, 0, tzinfo=UTC))
        with self.assertRaises(FatalError):
            await _run(account, period="range", date_from="02.10.2026", date_to="01.10.2026")

    def test_range_needs_a_start(self) -> None:
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "chat": "x", "period": "range"})


class FilterTest(unittest.IsolatedAsyncioTestCase):
    async def test_branch_at_any_depth(self) -> None:
        output = await _run(FakeAccount(), replies_to="10")
        self.assertEqual([m.message_id for m in output.messages], [15, 14, 11])

    async def test_branch_by_root_when_the_middle_is_outside(self) -> None:
        without_middle = [m for m in HISTORY if m["message_id"] not in (11, 14)]
        output = await _run(FakeAccount(without_middle), replies_to="10")
        self.assertEqual([m.message_id for m in output.messages], [15])

    async def test_authors_and_content(self) -> None:
        by_name = await _run(FakeAccount(), authors="@anya, 3")
        self.assertEqual([m.message_id for m in by_name.messages], [15, 13, 11])
        from_list = await _run(FakeAccount(), authors=["@BORIS"], replies_to="10")
        self.assertEqual([m.message_id for m in from_list.messages], [14])
        notes = await _run(FakeAccount(), content="video_note")
        self.assertEqual([m.message_id for m in notes.messages], [15])

    async def test_authors_output_and_truncated(self) -> None:
        output = await _run(FakeAccount(), limit=3)
        self.assertTrue(output.truncated)
        self.assertEqual([a.id for a in output.authors], [2, 1])
        self.assertEqual(output.usernames, ["@boris", "@Anya"])
        self.assertFalse((await _run(FakeAccount())).truncated)

    async def test_topic_is_passed(self) -> None:
        account = FakeAccount()
        await _run(account, thread_id="4105")
        self.assertEqual(account.calls[0][4], 4105)

    def test_ids_are_numbers(self) -> None:
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "chat": "x", "replies_to": "abc"})


class AccountClientTest(unittest.IsolatedAsyncioTestCase):
    async def test_until_and_topic_go_to_telegram(self) -> None:
        chat = tl.Channel(id=55, title="Гони", photo=tl.ChatPhotoEmpty(), date=None, megagroup=True)
        seen: dict[str, Any] = {}

        async def iter_messages(entity: Any, limit: int, **kwargs: Any):  # type: ignore[no-untyped-def]
            seen.update(kwargs)
            yield types.SimpleNamespace(
                id=7, date=NOW - timedelta(hours=1), message="m", photo=None,
                reply_to_msg_id=None, action=None, sender=None,
            )

        client = MagicMock()
        client.iter_messages = iter_messages
        client.get_input_entity = AsyncMock(return_value=chat)
        client.get_entity = AsyncMock(return_value=chat)
        until = NOW - timedelta(minutes=5)
        found = await TelegramUserClient(MagicMock()).history(
            client, -10055, NOW - timedelta(hours=2), 50, until, 4105
        )
        self.assertEqual(seen, {"offset_date": until, "reply_to": 4105})
        self.assertEqual([m["message_id"] for m in found], [7])
        await TelegramUserClient(MagicMock()).history(client, -10055, NOW - timedelta(hours=2), 50)
        self.assertEqual(seen, {"offset_date": None, "reply_to": None})  # as before


if __name__ == "__main__":
    unittest.main()
