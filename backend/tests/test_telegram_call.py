"""«Позвонить в Telegram» (TZ-aurora, этап 13): прозвон без разговора — звонок, ожидание ответа,
сброс; лимиты звонков; запрет в приватности; бот не звонит.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import hashlib
import sys
import types
import unittest
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from telethon import errors  # noqa: E402
from telethon.tl import types as tl  # noqa: E402
from telethon.tl.functions.messages import GetDhConfigRequest  # noqa: E402
from telethon.tl.functions.phone import DiscardCallRequest, RequestCallRequest  # noqa: E402

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.clients import telegram_user  # noqa: E402
from allautimize.application.clients.telegram_user import TelegramUserClient  # noqa: E402
from allautimize.application.executor.context import BoundTelegramAccount  # noqa: E402

BLOCK = default_registry().get("telegram.call", 1)
#: A small prime instead of the 2048-bit one of Telegram: the arithmetic is the same.
DH = tl.messages.DhConfig(g=3, p=(2**127 - 1).to_bytes(256, "big"), version=1, random=b"\x01" * 256)
PERSON = tl.User(id=42, access_hash=7, first_name="Дежурный", username="duty")


class FakeClient:
    """Telethon client: answers the requests, pushes the states of the call to its handler."""

    def __init__(self, after_request: list[Any] | None = None, refuse: Exception | None = None) -> None:
        self.after_request = after_request or []
        self.refuse = refuse
        self.sent: list[Any] = []
        self.handlers: list[Any] = []
        self.get_input_entity = AsyncMock(return_value=tl.InputPeerUser(user_id=42, access_hash=7))

    def add_event_handler(self, callback: Any, event: Any) -> None:
        self.handlers.append(callback)

    def remove_event_handler(self, callback: Any, event: Any) -> None:
        self.handlers.remove(callback)

    async def __call__(self, request: Any) -> Any:
        self.sent.append(request)
        if isinstance(request, GetDhConfigRequest):
            return DH
        if isinstance(request, RequestCallRequest):
            if self.refuse is not None:
                raise self.refuse
            for state in self.after_request:
                for handler in list(self.handlers):
                    asyncio.get_running_loop().call_soon(
                        asyncio.ensure_future, handler(tl.UpdatePhoneCall(phone_call=state))
                    )
            return MagicMock(phone_call=_waiting())
        if isinstance(request, DiscardCallRequest):
            return MagicMock()
        raise AssertionError(request)


def _waiting() -> Any:
    return tl.PhoneCallWaiting(
        id=900, access_hash=5, date=0, admin_id=1, participant_id=42, protocol=MagicMock()
    )


def _ring(client: FakeClient, seconds: float = 0.3) -> bool:
    return asyncio.run(TelegramUserClient(MagicMock()).ring(client, "@duty", seconds))  # type: ignore[arg-type]


class RingTest(unittest.TestCase):
    def test_picked_up_and_hung_up(self) -> None:
        accepted = tl.PhoneCallAccepted(
            id=900, access_hash=5, date=0, admin_id=1, participant_id=42, g_b=b"x", protocol=MagicMock()
        )
        client = FakeClient([accepted])
        self.assertTrue(_ring(client))
        discard = client.sent[-1]
        self.assertIsInstance(discard, DiscardCallRequest)
        self.assertIsInstance(discard.reason, tl.PhoneCallDiscardReasonHangup)
        self.assertEqual((discard.peer.id, discard.duration), (900, 0))
        self.assertEqual(client.handlers, [])  # the handler is removed

    def test_declined(self) -> None:
        declined = tl.PhoneCallDiscarded(id=900, reason=tl.PhoneCallDiscardReasonBusy())
        self.assertFalse(_ring(FakeClient([declined])))

    def test_no_answer_is_missed(self) -> None:
        other = tl.PhoneCallDiscarded(id=111)  # another call: not ours
        client = FakeClient([other])
        self.assertFalse(_ring(client, seconds=0.1))
        self.assertIsInstance(client.sent[-1].reason, tl.PhoneCallDiscardReasonMissed)

    def test_privacy(self) -> None:
        client = FakeClient(refuse=errors.UserPrivacyRestrictedError(request=None))
        with self.assertRaises(FatalError) as caught:
            _ring(client)
        self.assertIn("звонить", str(caught.exception))
        self.assertEqual(client.handlers, [])

    def test_request_carries_the_hash_of_g_a(self) -> None:
        client = FakeClient([], refuse=None)
        with patch.object(telegram_user.secrets, "token_bytes", return_value=b"\x00" * 256):
            _ring(client, seconds=0.05)
        request = next(r for r in client.sent if isinstance(r, RequestCallRequest))
        modulus = int.from_bytes(DH.p, "big")
        g_a = pow(3, int.from_bytes(b"\x01" * 256, "big"), modulus)  # own a = 0 xor random
        self.assertEqual(request.g_a_hash, hashlib.sha256(g_a.to_bytes(256, "big")).digest())
        self.assertFalse(request.video)


class LimitTest(unittest.IsolatedAsyncioTestCase):
    def _account(self, hits: list[int | None]) -> tuple[BoundTelegramAccount, AsyncMock]:
        account = BoundTelegramAccount.__new__(BoundTelegramAccount)
        account._limiter = MagicMock(hit=AsyncMock(side_effect=hits))
        account._data = MagicMock(user_id=1)
        ring = AsyncMock(return_value=True)
        account._client = MagicMock(ring=ring)
        account._connected = AsyncMock(return_value="client")  # type: ignore[method-assign]
        return account, ring

    async def test_limits(self) -> None:
        account, ring = self._account([None, None])
        self.assertTrue(await account.ring("@Duty", 30))
        ring.assert_awaited_once_with("client", "@Duty", 30)
        keys = [c.args[0] for c in account._limiter.hit.await_args_list]
        self.assertEqual(keys, ["tg:user:1:ring:@duty", "tg:user:1:rings"])
        for hits in ([60], [None, 3600]):
            account, ring = self._account(hits)
            with self.assertRaises(FatalError):
                await account.ring("@duty", 30)
            ring.assert_not_awaited()


class BlockTest(unittest.IsolatedAsyncioTestCase):
    async def test_ports(self) -> None:
        for answered, port in ((True, "answered"), (False, "no_answer")):
            bot = MagicMock(ring=AsyncMock(return_value=answered))
            settings = BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "person": "42"})
            result = await BLOCK.run(settings, MagicMock(telegram=AsyncMock(return_value=bot)))
            self.assertEqual(result.port, port)
            bot.ring.assert_awaited_once_with(42, 30)

    def test_settings(self) -> None:
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "person": "Дежурный"})
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"credential_id": str(uuid.uuid4()), "person": "@d", "ring_seconds": 90})
        self.assertEqual(BLOCK.retry.max_attempts, 1)


if __name__ == "__main__":
    unittest.main()
