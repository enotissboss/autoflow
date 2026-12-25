"""Telegram-аккаунт (юзербот): типы подключений, сообщения аккаунта, вход по коду, запуск.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
import uuid
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from pydantic import SecretStr  # noqa: E402
from telethon.tl import types as tl  # noqa: E402

from allautimize.application.blocks.base import FatalError, TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.credential_kinds import (  # noqa: E402
    TELEGRAM_BOT_CREDENTIAL,
    TELEGRAM_CREDENTIAL,
    TELEGRAM_USER_CREDENTIAL,
    accepted_types,
    fits,
    overlaps,
)
from allautimize.application.blocks.graph import GraphValidator  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.clients.bot import TelegramUpdate  # noqa: E402
from allautimize.application.clients.telegram_user import (  # noqa: E402
    AccountLogin,
    AccountMe,
    PasswordNeeded,
    file_id_of,
    message_payload,
)
from allautimize.application.executor.context import (  # noqa: E402
    BoundTelegramAccount,
    BoundTelegramBot,
    RunContext,
)
from allautimize.application.models.app.graph import Graph  # noqa: E402
from allautimize.application.services.credential_types import (  # noqa: E402
    TelegramUserData,
    default_credential_types,
)
from allautimize.application.services.credentials import (  # noqa: E402
    CredentialService,
    DuplicateAccountError,
)
from allautimize.application.services.telegram_login import TelegramLoginService  # noqa: E402
from allautimize.core.models.exceptions.base import (  # noqa: E402
    NotFoundError,
    ValidationFailedError,
)

_CRED = "11111111-1111-1111-1111-111111111111"
_HASH = "0123456789abcdef0123456789abcdef"


def _latest(type_: str) -> Any:
    return max((b for b in default_registry().all() if b.type == type_), key=lambda b: b.version)


def _message(text: str = "", photo: Any = None, reply_to: int | None = None) -> Any:
    """Telethon-like message: only the fields the conversion reads."""
    return types.SimpleNamespace(
        id=42,
        date=datetime(2026, 10, 25, 12, 0, tzinfo=UTC),
        message=text,
        photo=photo,
        reply_to_msg_id=reply_to,
    )


class CredentialKindsTest(unittest.TestCase):
    def test_telegram_accepts_bot_and_account(self) -> None:
        self.assertEqual(
            accepted_types(TELEGRAM_CREDENTIAL),
            {TELEGRAM_BOT_CREDENTIAL, TELEGRAM_USER_CREDENTIAL},
        )
        self.assertTrue(fits(TELEGRAM_CREDENTIAL, TELEGRAM_USER_CREDENTIAL))
        self.assertFalse(fits(TELEGRAM_BOT_CREDENTIAL, TELEGRAM_USER_CREDENTIAL))
        self.assertTrue(fits(None, "openrouter"))
        self.assertTrue(overlaps(TELEGRAM_BOT_CREDENTIAL, TELEGRAM_CREDENTIAL))
        self.assertFalse(overlaps("openrouter", TELEGRAM_CREDENTIAL))

    def test_blocks_accept_account_except_bot_only(self) -> None:
        for type_ in (
            "telegram.message_received",
            "telegram.send_message",
            "telegram.send_photo",
            "telegram.wait_message",
            "telegram.forward_message",
            # TZ-aurora, этап 5: an account sees the reactions of a group too.
            "telegram.reaction_received",
            "telegram.wait_reaction",
        ):
            self.assertEqual(_latest(type_).credential_type, TELEGRAM_CREDENTIAL, type_)
        for type_ in (
            "telegram.ask_buttons",
            "telegram.button_pressed",
        ):
            self.assertEqual(_latest(type_).credential_type, TELEGRAM_BOT_CREDENTIAL, type_)

    def test_buttons_need_a_bot(self) -> None:
        send = _latest("telegram.send_message")
        graph = Graph.model_validate(
            {
                "schema_version": 1,
                "nodes": [
                    {
                        "id": n,
                        "type": send.type,
                        "version": send.version,
                        "ui": {"x": 0, "y": 0},
                        "settings": {
                            "credential_id": _CRED,
                            "chat_id": "5",
                            "text": "Привет",
                            "buttons": buttons,
                        },
                    }
                    for n, buttons in (("n1", []), ("n2", ["Да", "Нет"]))
                ],
                "edges": [],
            }
        )
        refs = {r.node_id: r.credential_type for r in GraphValidator(default_registry()).credential_refs(graph)}
        self.assertEqual(refs, {"n1": TELEGRAM_CREDENTIAL, "n2": TELEGRAM_BOT_CREDENTIAL})


class MessagePayloadTest(unittest.TestCase):
    def test_private_text_reads_like_bot_api(self) -> None:
        chat = tl.User(id=777, first_name="Анна", username="anna")
        payload = message_payload(_message("Привет", reply_to=40), chat, chat)
        self.assertEqual(payload["chat"], {"id": 777, "type": "private", "first_name": "Анна", "username": "anna"})
        self.assertEqual(payload["from"]["username"], "anna")
        self.assertEqual(payload["text"], "Привет")
        self.assertEqual(payload["reply_to_message"], {"message_id": 40})
        output = _latest("telegram.message_received").matches(
            _latest("telegram.message_received").parse_settings({"credential_id": _CRED}),
            TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, payload),
        )
        self.assertIsNotNone(output)
        self.assertEqual(output.text, "Привет")
        self.assertEqual(output.message.chat.id, 777)

    def test_photo_in_supergroup_points_to_the_message(self) -> None:
        chat = tl.Channel(
            id=123, title="Заявки", photo=tl.ChatPhotoEmpty(), date=None, megagroup=True
        )
        sender = tl.User(id=5, first_name="Борис")
        photo = types.SimpleNamespace(
            id=99,
            sizes=[types.SimpleNamespace(w=90, h=60), types.SimpleNamespace(w=1280, h=853)],
        )
        payload = message_payload(_message("подпись", photo=photo), chat, sender)
        self.assertEqual(payload["chat"]["id"], -1000000000123)
        self.assertEqual(payload["chat"]["type"], "supergroup")
        self.assertEqual(payload["caption"], "подпись")
        self.assertNotIn("text", payload)
        self.assertEqual(payload["photo"][0]["file_id"], file_id_of(-1000000000123, 42))
        self.assertEqual(payload["photo"][0]["width"], 1280)

    def test_channel_post_has_no_author(self) -> None:
        chat = tl.Channel(id=1, title="Новости", photo=tl.ChatPhotoEmpty(), date=None, broadcast=True)
        payload = message_payload(_message("пост"), chat, chat)
        self.assertNotIn("from", payload)
        self.assertEqual(payload["chat"]["type"], "channel")

    def test_dedup_of_accounts_is_stable(self) -> None:
        self.assertEqual(TelegramUpdate(update_id=7, message={}, key="u5_42").dedup, "u5_42")
        self.assertEqual(TelegramUpdate(update_id=7, message={}).dedup, "7")


class RunContextAccountTest(unittest.IsolatedAsyncioTestCase):
    def _ctx(self, secret: Any) -> RunContext:
        execution = MagicMock(id=uuid.uuid4(), automation_id=uuid.uuid4(), is_test=True, trigger_payload={})
        secrets = MagicMock(telegram=AsyncMock(return_value=secret))
        limiter = MagicMock(wait_for_slot=AsyncMock(return_value=True))
        bots = MagicMock()
        bots.get.return_value = MagicMock(id=1)
        return RunContext(
            execution, uuid.uuid4(), secrets, bots, *[MagicMock()] * 5, limiter, [], None, MagicMock()
        )

    async def test_account_secret_gives_an_account(self) -> None:
        data = TelegramUserData(
            api_id=1, api_hash=SecretStr(_HASH), session=SecretStr("s"), user_id=5
        )
        client = await self._ctx(data).telegram(uuid.uuid4())
        self.assertIsInstance(client, BoundTelegramAccount)
        with self.assertRaises(FatalError) as caught:
            await client.send_message(5, "Привет", None, [("Да", "b:0")])
        self.assertIn("только бот", caught.exception.message)

    async def test_bot_secret_gives_a_bot(self) -> None:
        client = await self._ctx("123456:" + "A" * 35).telegram(uuid.uuid4())
        self.assertIsInstance(client, BoundTelegramBot)


class _Logins:
    """In-memory ``TelegramLogins``."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}

    async def get(self, login_id: str) -> str | None:
        return self.data.get(login_id)

    async def set(self, login_id: str, state: str) -> None:
        self.data[login_id] = state

    async def update(self, login_id: str, state: str) -> None:
        self.data[login_id] = state

    async def delete(self, login_id: str) -> None:
        self.data.pop(login_id, None)


class _Box:
    """Encryption stub: JSON as is (the service only round-trips it)."""

    def encrypt(self, data: dict[str, Any]) -> bytes:
        import json

        return json.dumps(data).encode()

    def decrypt(self, token: bytes) -> dict[str, Any]:
        import json

        result: dict[str, Any] = json.loads(token)
        return result


class TelegramLoginTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.user = MagicMock(id=uuid.uuid4())
        self.telegram = MagicMock()
        self.telegram.send_code = AsyncMock(return_value=AccountLogin("s0", "hash"))
        self.telegram.log_out = AsyncMock()
        self.credentials = MagicMock()
        self.credentials.require_group_owner = AsyncMock()
        self.credentials.save_checked = AsyncMock(return_value=MagicMock(id=uuid.uuid4()))
        self.logins = _Logins()
        self.service = TelegramLoginService(
            self.logins, _Box(), self.telegram, self.credentials, default_credential_types()  # type: ignore[arg-type]
        )

    async def _start(self) -> str:
        step = await self.service.start(self.user, "", 12345, _HASH.upper(), "+7 999 123-45-67", None)
        self.assertEqual(step.step, "code")
        self.telegram.send_code.assert_awaited_once_with(12345, _HASH, "+79991234567")
        return step.login_id

    async def test_code_then_password_saves_the_account(self) -> None:
        login_id = await self._start()
        self.telegram.sign_in = AsyncMock(side_effect=PasswordNeeded("s1", "кот"))
        step = await self.service.code(self.user, login_id, "12345")
        self.assertEqual((step.step, step.hint), ("password", "кот"))
        self.telegram.check_password = AsyncMock(
            return_value=("s2", AccountMe(user_id=5, username="anna", first_name="Анна", phone=""))
        )
        step = await self.service.password(self.user, login_id, "secret")
        self.assertEqual(step.step, "done")
        self.telegram.check_password.assert_awaited_once_with(12345, _HASH, "s1", "secret")
        _, spec, name, data, group_id = self.credentials.save_checked.await_args.args
        self.assertEqual(spec.type, TELEGRAM_USER_CREDENTIAL)
        self.assertEqual(name, "@anna")
        self.assertEqual((data.session.get_secret_value(), data.user_id), ("s2", 5))
        self.assertEqual(self.logins.data, {})  # the state is forgotten

    async def test_login_of_another_user_is_not_found(self) -> None:
        login_id = await self._start()
        with self.assertRaises(NotFoundError):
            await self.service.code(MagicMock(id=uuid.uuid4()), login_id, "12345")

    async def test_wrong_phone_is_rejected_before_telegram(self) -> None:
        with self.assertRaises(ValidationFailedError):
            await self.service.start(self.user, "", 1, _HASH, "abc", None)
        self.telegram.send_code.assert_not_awaited()

    async def test_duplicate_account_ends_the_new_session(self) -> None:
        login_id = await self._start()
        self.telegram.sign_in = AsyncMock(
            return_value=("s1", AccountMe(user_id=5, username=None, first_name="Анна", phone=""))
        )
        self.credentials.save_checked = AsyncMock(side_effect=DuplicateAccountError)
        with self.assertRaises(DuplicateAccountError):
            await self.service.code(self.user, login_id, "12345")
        self.telegram.log_out.assert_awaited_once_with(12345, _HASH, "s1")

    async def test_account_is_not_created_by_the_form(self) -> None:
        service = CredentialService(
            MagicMock(), MagicMock(), default_credential_types(), MagicMock(), *[MagicMock()] * 8
        )
        with self.assertRaises(ValidationFailedError):
            await service.create(self.user, TELEGRAM_USER_CREDENTIAL, "x", {})


if __name__ == "__main__":
    unittest.main()
