"""«Сообщение по ID» и цепочка ответов (TZ-aurora, этап 3): блок, чтение аккаунтом вверх по
ответам, дозаполнение ответа в триггере аккаунта.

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

from allautimize.application.blocks.base import FatalError, TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.clients.bot import TelegramUpdate  # noqa: E402
from allautimize.application.clients.telegram_user import TelegramUserClient  # noqa: E402
from allautimize.application.executor.workers.telegram_listener import (  # noqa: E402
    TelegramListener,
    fills_reply,
)

REGISTRY = default_registry()
BLOCK = REGISTRY.get("telegram.get_message", 1)
TRIGGER = REGISTRY.get("telegram.message_received", 3)
CHAT = {"id": -1001234567890, "type": "supergroup", "title": "Лиды"}
NOW = datetime.now(UTC)


def _payload(mid: int, text: str, reply: int = 0) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "message_id": mid,
        "date": int(NOW.timestamp()),
        "chat": CHAT,
        "from": {"id": mid, "first_name": f"u{mid}", "username": f"user{mid}"},
        "text": text,
    }
    if reply:
        payload["reply_to_message"] = {"message_id": reply}
    return payload


class FakeAccount:
    def __init__(self, chain: list[dict[str, Any]]) -> None:
        self.chain = chain
        self.calls: list[tuple[Any, ...]] = []

    async def message_chain(self, chat: Any, message_id: int, depth: int = 0) -> Any:
        self.calls.append((chat, message_id, depth))
        return self.chain[: depth + 1]


async def _run(account: FakeAccount, **settings: Any) -> Any:
    parsed = BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "chat": "-1001234567890", **settings})
    ctx = MagicMock(telegram=AsyncMock(return_value=account))
    return await BLOCK.run(parsed, ctx)


class BlockTest(unittest.IsolatedAsyncioTestCase):
    CHAIN = [
        _payload(30, "отказ @example_user2", reply=20),
        _payload(20, "уточните лид", reply=10),
        _payload(10, "Ордер 5512\nЛид: Иванов Пётр"),
    ]

    async def test_one_message(self) -> None:
        account = FakeAccount(self.CHAIN)
        result = await _run(account, message_id="30")
        self.assertEqual(result.port, "found")
        self.assertEqual(account.calls, [(-1001234567890, 30, 0)])
        self.assertEqual(result.output.message.text, "отказ @example_user2")
        self.assertEqual(result.output.chain, [])
        self.assertEqual(result.output.root.message_id, 30)

    async def test_chain_to_the_order(self) -> None:
        result = await _run(FakeAccount(self.CHAIN), message_id="30", chain=True)
        self.assertEqual([m.message_id for m in result.output.chain], [20, 10])
        self.assertIn("Лид: Иванов Пётр", result.output.root.text)
        self.assertEqual(result.output.root.link, "https://t.me/c/1234567890/10")

    async def test_not_found(self) -> None:
        result = await _run(FakeAccount([]), message_id="99")
        self.assertEqual(result.port, "not_found")
        self.assertFalse(result.output.found)
        self.assertEqual(result.output.message.message_id, 0)

    def test_id_is_a_number(self) -> None:
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "chat": "x", "message_id": "abc"})


def _tl_message(mid: int, reply: int | None) -> Any:
    return types.SimpleNamespace(
        id=mid, date=NOW - timedelta(minutes=mid), message=f"m{mid}", photo=None,
        reply_to_msg_id=reply, reply_to=None, action=None, sender=None,
    )


class AccountClientTest(unittest.IsolatedAsyncioTestCase):
    def _client(self, messages: dict[int, Any]) -> Any:
        chat = tl.Channel(id=1234567890, title="Лиды", photo=tl.ChatPhotoEmpty(), date=None, megagroup=True)
        client = MagicMock()
        client.get_input_entity = AsyncMock(return_value=chat)
        client.get_entity = AsyncMock(return_value=chat)
        client.get_messages = AsyncMock(side_effect=lambda entity, ids: messages.get(ids))
        return client

    async def test_walks_up_to_the_root(self) -> None:
        client = self._client({3: _tl_message(3, 2), 2: _tl_message(2, 1), 1: _tl_message(1, None)})
        chain = await TelegramUserClient(MagicMock()).message_chain(client, -1001234567890, 3, 20)
        self.assertEqual([m["message_id"] for m in chain], [3, 2, 1])
        self.assertEqual(chain[0]["reply_to_message"], {"message_id": 2})

    async def test_depth_and_deleted_parent(self) -> None:
        client = self._client({3: _tl_message(3, 2), 2: _tl_message(2, 1)})
        reader = TelegramUserClient(MagicMock())
        self.assertEqual(len(await reader.message_chain(client, -1001234567890, 3, 0)), 1)
        self.assertEqual(len(await reader.message_chain(client, -1001234567890, 3, 20)), 2)  # 1 deleted
        self.assertEqual(await reader.message_chain(client, -1001234567890, 9, 20), [])


def _trigger(**settings: Any) -> Any:
    parsed = TRIGGER.parse_settings({"credential_id": str(uuid.uuid4()), **settings})
    return MagicMock(owner_id="o", settings=parsed)


class FillReplyTest(unittest.IsolatedAsyncioTestCase):
    def test_only_wanted_chats(self) -> None:
        self.assertFalse(fills_reply(_trigger(), CHAT["id"]))
        self.assertTrue(fills_reply(_trigger(fill_reply=True), CHAT["id"]))
        self.assertFalse(fills_reply(_trigger(fill_reply=True, chat_ids=[-100777]), CHAT["id"]))
        self.assertFalse(fills_reply(_trigger(fill_reply=True, exclude_chat_ids=[CHAT["id"]]), CHAT["id"]))

    async def _fill(self, triggers: list[Any], secret: Any) -> tuple[TelegramUpdate, AsyncMock]:
        listener = TelegramListener.__new__(TelegramListener)
        listener._accounts = MagicMock(get=AsyncMock(return_value="client"))
        update = TelegramUpdate(update_id=1, message=_payload(30, "отказ", reply=20))
        reader = AsyncMock(return_value=[_payload(20, "Ордер 5512")])
        with unittest.mock.patch.object(TelegramUserClient, "message_chain", reader):
            await listener._fill_replies(secret, [update], triggers)
        return update, reader

    async def test_reply_is_filled_for_the_trigger(self) -> None:
        secret = MagicMock(api_id=1)
        update, reader = await self._fill([_trigger(fill_reply=True)], secret)
        self.assertEqual(reader.await_args.args, ("client", CHAT["id"], 20, 0))
        output = TRIGGER.matches(
            _trigger().settings, TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, update.message)
        )
        self.assertEqual(output.message.reply_to.text, "Ордер 5512")
        self.assertEqual(output.message.reply_to.from_.username, "user20")

    async def test_no_request_without_the_setting_or_for_a_bot(self) -> None:
        _, reader = await self._fill([_trigger()], MagicMock(api_id=1))
        reader.assert_not_awaited()
        _, reader = await self._fill([_trigger(fill_reply=True)], "bot-token")
        reader.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
