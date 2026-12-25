"""Реакции через аккаунт (TZ-aurora, этап 5): обновление Telegram с последними реакциями → та же
форма, что у бота; «Реакция в Telegram» и «Ждать реакцию» принимают аккаунт.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import itertools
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

from allautimize.application.blocks.base import TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.credential_kinds import (  # noqa: E402
    TELEGRAM_CREDENTIAL,
    TELEGRAM_USER_CREDENTIAL,
    accepted_types,
)
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.clients.telegram_user import TelegramAccounts  # noqa: E402

REGISTRY = default_registry()
NOW = datetime.now(UTC)
GROUP = tl.PeerChannel(channel_id=1234567890)


def _reaction(user: int, emoji: str, minutes_ago: int = 1, my: bool = False) -> Any:
    return tl.MessagePeerReaction(
        peer_id=tl.PeerUser(user_id=user),
        date=NOW - timedelta(minutes=minutes_ago),
        reaction=tl.ReactionEmoji(emoticon=emoji),
        my=my,
    )


def _update(*recent: Any) -> Any:
    return tl.UpdateMessageReactions(
        peer=GROUP,
        msg_id=77,
        reactions=tl.MessageReactions(results=[], recent_reactions=list(recent)),
    )


class AccountTest(unittest.IsolatedAsyncioTestCase):
    async def _updates(self, update: Any, users: dict[int, Any]) -> list[Any]:
        accounts = TelegramAccounts.__new__(TelegramAccounts)
        accounts._ids = itertools.count(1)

        async def get_entity(peer: Any) -> Any:
            if peer.user_id not in users:
                raise ValueError("unknown")
            return users[peer.user_id]

        account = MagicMock(queue=asyncio.Queue(), client=MagicMock(get_entity=get_entity))
        await accounts._on_reactions(account, update)
        found = []
        while not account.queue.empty():
            found.append(account.queue.get_nowait())
        return found

    async def test_fresh_reactions_of_others(self) -> None:
        anya = tl.User(id=5, first_name="Аня", username="anya")
        found = await self._updates(
            _update(
                _reaction(5, "👍"),
                _reaction(6, "🔥"),  # an unknown person: only the id
                _reaction(7, "👍", minutes_ago=30),  # old, came again with the list
                _reaction(8, "👍", my=True),  # the account itself
            ),
            {5: anya},
        )
        self.assertEqual(len(found), 2)
        first, second = (u.reaction for u in found)
        self.assertEqual(first["chat"]["id"], -1001234567890)
        self.assertEqual(first["message_id"], 77)
        self.assertEqual(first["user"]["username"], "anya")
        self.assertEqual(first["new_reaction"], [{"type": "emoji", "emoji": "👍"}])
        self.assertEqual(second["user"], {"id": 6})
        self.assertTrue(found[0].dedup.startswith("r-1001234567890_77_5_👍_"))

    async def test_same_reaction_has_the_same_key(self) -> None:
        reaction = _reaction(5, "👍")
        first = await self._updates(_update(reaction), {})
        again = await self._updates(_update(reaction, _reaction(9, "✅")), {})
        self.assertEqual(first[0].dedup, again[0].dedup)  # the run starts once

    async def test_custom_emoji_is_skipped(self) -> None:
        custom = tl.MessagePeerReaction(
            peer_id=tl.PeerUser(user_id=5), date=NOW, reaction=tl.ReactionCustomEmoji(document_id=1)
        )
        self.assertEqual(await self._updates(_update(custom), {}), [])


class BlocksTest(unittest.TestCase):
    def test_account_is_accepted(self) -> None:
        for type_ in ("telegram.reaction_received", "telegram.wait_reaction"):
            with self.subTest(type_=type_):
                block = REGISTRY.get(type_, 1)
                self.assertEqual(block.credential_type, TELEGRAM_CREDENTIAL)
                self.assertIn(TELEGRAM_USER_CREDENTIAL, accepted_types(block.credential_type))

    def test_trigger_reads_the_account_reaction(self) -> None:
        block = REGISTRY.get("telegram.reaction_received", 1)
        settings = block.parse_settings({"credential_id": str(uuid.uuid4()), "emojis": ["👍"]})
        payload = {
            "chat": {"id": -1001234567890},
            "message_id": 77,
            "user": {"id": 5, "username": "anya"},
            "date": 1,
            "old_reaction": [],
            "new_reaction": [{"type": "emoji", "emoji": "👍"}],
        }
        output = block.matches(settings, TriggerEvent(TriggerKind.TELEGRAM_REACTION, payload))
        self.assertEqual((output.emoji, output.user.username, output.message_id), ("👍", "anya", 77))


if __name__ == "__main__":
    unittest.main()
