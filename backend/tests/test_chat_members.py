"""«Участники чата» (TZ-aurora, этап 6): список участников группы аккаунтом, без ботов и удалённых.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from telethon import errors  # noqa: E402
from telethon import types as tl  # noqa: E402

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.clients.telegram_user import TelegramUserClient  # noqa: E402

BLOCK = default_registry().get("telegram.chat_members", 1)
MEMBERS = [
    {"id": 1, "is_bot": False, "first_name": "Аня", "username": "anya"},
    {"id": 2, "is_bot": False, "first_name": "Борис", "username": ""},
    {"id": 3, "is_bot": True, "first_name": "Яша", "username": "example_bot"},
]


class FakeAccount:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, int]] = []

    async def chat_members(self, chat: Any, limit: int) -> Any:
        self.calls.append((chat, limit))
        return MEMBERS


async def _run(account: FakeAccount, **settings: Any) -> Any:
    parsed = BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "chat": "-1004462860717", **settings})
    return (await BLOCK.run(parsed, MagicMock(telegram=AsyncMock(return_value=account)))).output


class BlockTest(unittest.IsolatedAsyncioTestCase):
    async def test_people_without_bots(self) -> None:
        account = FakeAccount()
        output = await _run(account)
        self.assertEqual(account.calls, [(-1004462860717, 1000)])
        self.assertEqual(output.ids, [1, 2])
        self.assertEqual(output.usernames, ["@anya"])
        self.assertEqual(output.count, 2)

    async def test_with_bots(self) -> None:
        output = await _run(FakeAccount(), with_bots=True, limit=50)
        self.assertEqual(output.usernames, ["@anya", "@example_bot"])


class AccountClientTest(unittest.IsolatedAsyncioTestCase):
    def _client(self, users: list[Any] | Exception) -> Any:
        chat = tl.Channel(id=55, title="Арбитраж", photo=tl.ChatPhotoEmpty(), date=None, megagroup=True)

        async def iter_participants(entity: Any, limit: int):  # type: ignore[no-untyped-def]
            if isinstance(users, Exception):
                raise users
            for user in users[:limit]:
                yield user

        client = MagicMock(iter_participants=iter_participants)
        client.get_input_entity = AsyncMock(return_value=chat)
        return client

    async def test_deleted_accounts_are_skipped(self) -> None:
        client = self._client(
            [
                tl.User(id=1, first_name="Аня", username="anya"),
                tl.User(id=2, deleted=True),
                tl.User(id=3, first_name="Яша", bot=True),
            ]
        )
        found = await TelegramUserClient(MagicMock()).chat_members(client, -10055, 100)
        self.assertEqual([(m["id"], m["is_bot"]) for m in found], [(1, False), (3, True)])

    async def test_hidden_members(self) -> None:
        client = self._client(errors.ChatAdminRequiredError(request=None))
        with self.assertRaises(FatalError) as caught:
            await TelegramUserClient(MagicMock()).chat_members(client, -10055, 100)
        self.assertIn("скрытыми участниками", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
