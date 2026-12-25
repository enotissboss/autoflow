"""Credential details (contract v0.12): ``CredentialService.info`` and ``usages``, no secret leaks.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

try:  # without .env the real settings do not load; the service does not need them here
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.models.db.automations import AutomationStatus  # noqa: E402
from allautimize.application.models.db.credentials import (  # noqa: E402
    CredentialSecret,
    CredentialUsage,
)
from allautimize.application.services.credential_types import (  # noqa: E402
    default_credential_types,
)
from allautimize.application.services.credentials import CredentialService  # noqa: E402

_USER = MagicMock(id=uuid.uuid4())
_GOOGLE_KEY = {
    "type": "service_account",
    "client_email": "bot@proj.iam.gserviceaccount.com",
    "project_id": "proj",
    "private_key": rsa.generate_private_key(public_exponent=65537, key_size=1024)
    .private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    .decode(),
    "token_uri": "https://oauth2.googleapis.com/token",
}


def _service(
    type_: str, data: dict[str, Any], sheets: MagicMock | None = None
) -> tuple[CredentialService, MagicMock, MagicMock]:
    repo = MagicMock()
    repo.get_secret = AsyncMock(
        return_value=CredentialSecret(id=uuid.uuid4(), owner_id=_USER.id, type=type_, data_encrypted=b"x")
    )
    # Личное подключение пользователя: доступ к нему есть.
    repo.get_any = AsyncMock(return_value=MagicMock(owner_id=_USER.id, group_id=None))
    box = MagicMock()
    box.decrypt.return_value = data
    checker = MagicMock()
    service = CredentialService(
        repo, box, default_credential_types(), checker, sheets or MagicMock(), *[MagicMock()] * 6
    )
    return service, repo, checker


class CredentialInfoTest(unittest.IsolatedAsyncioTestCase):
    async def test_telegram_one_request_gives_check_and_details(self) -> None:
        service, _, checker = _service("telegram_bot", {"token": "123456:" + "A" * 35})
        details = {
            "username": "sales_bot",
            "first_name": "Продажи",
            "can_join_groups": True,
            "can_read_all_group_messages": False,
        }
        checker.telegram_bot_details = AsyncMock(return_value=details)
        checker.check_telegram_bot = AsyncMock()
        info = await service.info(_USER, uuid.uuid4())
        self.assertTrue(info.ok)
        self.assertEqual(info.message, "Подключено: @sales_bot")
        self.assertEqual(info.details, details)
        checker.check_telegram_bot.assert_not_called()

    async def test_openrouter_limit(self) -> None:
        service, _, checker = _service("openrouter", {"api_key": "sk-or-v1-" + "a" * 64})
        checker.openrouter_details = AsyncMock(
            return_value={"limit": 10, "limit_remaining": 7.5, "usage_monthly": 2.5}
        )
        info = await service.info(_USER, uuid.uuid4())
        self.assertTrue(info.ok)
        self.assertEqual(info.details["limit_remaining"], 7.5)
        self.assertIn("7.50", info.message)

    async def test_google_failed_check_keeps_key_fields(self) -> None:
        service, _, checker = _service("google_service_account", {"key_json": _json(_GOOGLE_KEY)})
        checker.check_google_service_account = AsyncMock(side_effect=FatalError("Google не принял ключ"))
        info = await service.info(_USER, uuid.uuid4())
        self.assertFalse(info.ok)
        self.assertEqual(info.message, "Google не принял ключ")
        self.assertEqual(
            info.details, {"client_email": "bot@proj.iam.gserviceaccount.com", "project_id": "proj"}
        )
        self.assertNotIn("private_key", str(info.details))

    async def test_usages_from_repository(self) -> None:
        service, repo, _ = _service("telegram_bot", {})
        row = CredentialUsage(automation_id=uuid.uuid4(), name="Заявки", status=AutomationStatus.ACTIVE)
        repo.list_usages = AsyncMock(return_value=[row])
        cid = uuid.uuid4()
        self.assertEqual(await service.usages(_USER, cid), [row])
        repo.list_usages.assert_awaited_once_with(cid, _USER.id)


class CheckSheetTest(unittest.IsolatedAsyncioTestCase):
    _LINK = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz_012345/edit#gid=0"

    async def test_access_gives_title(self) -> None:
        sheets = MagicMock(spreadsheet_title=AsyncMock(return_value="Заявки"))
        service, _, _ = _service("google_service_account", {"key_json": _json(_GOOGLE_KEY)}, sheets)
        ok, title, message = await service.check_sheet(_USER, uuid.uuid4(), self._LINK)
        self.assertTrue(ok)
        self.assertEqual(title, "Заявки")
        self.assertIn("«Заявки»", message)
        self.assertEqual(sheets.spreadsheet_title.await_args.args[1], "1AbCdEfGhIjKlMnOpQrStUvWxYz_012345")

    async def test_no_access_is_ok_false_with_text(self) -> None:
        sheets = MagicMock(spreadsheet_title=AsyncMock(side_effect=FatalError("Нет доступа к таблице")))
        service, _, _ = _service("google_service_account", {"key_json": _json(_GOOGLE_KEY)}, sheets)
        self.assertEqual(
            await service.check_sheet(_USER, uuid.uuid4(), self._LINK),
            (False, None, "Нет доступа к таблице"),
        )

    async def test_bad_link_and_wrong_type(self) -> None:
        service, _, _ = _service("google_service_account", {"key_json": _json(_GOOGLE_KEY)})
        ok, _, message = await service.check_sheet(_USER, uuid.uuid4(), "не ссылка")
        self.assertFalse(ok)
        self.assertIn("ссылку", message)
        bot, _, _ = _service("telegram_bot", {})
        self.assertEqual(
            (await bot.check_sheet(_USER, uuid.uuid4(), self._LINK))[2], "Это не подключение Google"
        )


def _json(value: dict[str, Any]) -> str:
    import json

    return json.dumps(value)


if __name__ == "__main__":
    unittest.main()
