"""Connecting a Telegram account (userbot): phone → code from Telegram → 2FA password.

The state between the steps lives in Redis for 10 minutes, encrypted like the secrets of
credentials; it belongs to the user who started the login. Neither the code, nor the password,
nor the session is logged or returned.
"""

import re
import secrets
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import SecretStr, ValidationError

from allautimize.application.blocks.base import FatalError, RetryableError
from allautimize.application.blocks.telegram.base import TELEGRAM_USER_CREDENTIAL
from allautimize.application.clients.telegram_user import (
    AccountLogin,
    AccountMe,
    PasswordNeeded,
    TelegramLogin,
)
from allautimize.application.models.db.credentials import Credential
from allautimize.application.models.db.users import User
from allautimize.application.repositories.redis.telegram_logins import TelegramLogins
from allautimize.application.services.credential_types import (
    CredentialTypeRegistry,
    TelegramUserData,
)
from allautimize.application.services.credentials import (
    CredentialCheckUnavailableError,
    CredentialService,
    DuplicateAccountError,
)
from allautimize.core.logger import get_logger
from allautimize.core.models.base import BaseAPIException
from allautimize.core.models.exceptions.base import NotFoundError, ValidationFailedError
from allautimize.infrastructure.crypto import SecretBox, SecretDecryptError

__all__ = ["TelegramLoginService", "LoginStep", "TelegramWaitError"]

logger = get_logger(__name__)

#: re.Pattern: Phone in the international format, after spaces, dashes and brackets are removed.
_PHONE = re.compile(r"^\+?\d{8,15}$")
#: re.Pattern: api_hash of my.telegram.org.
_API_HASH = re.compile(r"^[0-9a-f]{32}$")


class TelegramWaitError(BaseAPIException):
    """Telegram asks to wait before the next login attempt."""

    message = "Telegram просит подождать перед следующей попыткой входа."
    status_code = 429
    code = "too_many_requests"


@dataclass(frozen=True)
class LoginStep:
    """What the login needs next.

    Attributes:
        login_id: Id of the login for the next step.
        step: ``code``, ``password`` or ``done``.
        hint: Hint of the 2FA password (``password`` step).
        credential: The saved credential (``done``).
    """

    login_id: str
    step: str
    hint: str | None = None
    credential: Credential | None = None


class TelegramLoginService:
    """Login of Telegram accounts into credentials."""

    def __init__(
        self,
        logins: TelegramLogins,
        box: SecretBox,
        telegram: TelegramLogin,
        credentials: CredentialService,
        types: CredentialTypeRegistry,
    ) -> None:
        """Init.

        Args:
            logins: States of logins between steps.
            box: Encryption of the states.
            telegram: Short connections to Telegram.
            credentials: Saving of the credential at the end.
            types: Known credential types.
        """
        self._logins = logins
        self._box = box
        self._telegram = telegram
        self._credentials = credentials
        self._types = types

    async def start(
        self,
        user: User,
        name: str,
        api_id: int,
        api_hash: str,
        phone: str,
        group_id: UUID | None,
    ) -> LoginStep:
        """Ask Telegram to send the code.

        Raises:
            EmptyResult: The user is not in the group (404).
            ForbiddenError: Not the owner of the group (403).
            ValidationFailedError: Wrong api_id/api_hash or phone (422).
            TelegramWaitError: Telegram asks to wait (429).
            CredentialCheckUnavailableError: Telegram is unavailable (503).
        """
        await self._credentials.require_group_owner(user, group_id)
        phone = re.sub(r"[\s\-()]", "", phone)
        api_hash = api_hash.strip().lower()
        errors = []
        if not _PHONE.match(phone):
            errors.append(("phone", "Номер в международном формате, например +79991234567"))
        if not _API_HASH.match(api_hash):
            errors.append(("api_hash", "api_hash — 32 символа из my.telegram.org"))
        if api_id <= 0:
            errors.append(("api_id", "api_id — число из my.telegram.org"))
        if errors:
            raise ValidationFailedError(
                [{"loc": ["body", f], "msg": m, "type": "value_error"} for f, m in errors],
                errors[0][1],
            )
        phone = phone if phone.startswith("+") else f"+{phone}"
        login = await self._step(self._telegram.send_code(api_id, api_hash, phone), "phone")
        login_id = secrets.token_urlsafe(16)
        state = {
            "owner_id": str(user.id),
            "group_id": str(group_id) if group_id else None,
            "name": name,
            "api_id": api_id,
            "api_hash": api_hash,
            "phone": phone,
            "session": login.session,
            "phone_code_hash": login.phone_code_hash,
        }
        await self._logins.set(login_id, self._encrypt(state))
        logger.info("Telegram account login started.", extra={"context": {"user_id": str(user.id)}})
        return LoginStep(login_id, "code")

    async def code(self, user: User, login_id: str, code: str) -> LoginStep:
        """Check the code; the account with a 2FA password goes to the password step.

        Raises:
            NotFoundError: No such login of the user, or it is over (404).
            ValidationFailedError: Wrong or expired code (422).
            DuplicateAccountError: The account is connected already (409).
            TelegramWaitError: Telegram asks to wait (429).
            CredentialCheckUnavailableError: Telegram is unavailable (503).
        """
        state = await self._state(user, login_id)
        login = AccountLogin(state["session"], state["phone_code_hash"])
        try:
            session, me = await self._step(
                self._telegram.sign_in(
                    state["api_id"], state["api_hash"], login, state["phone"], code
                ),
                "code",
            )
        except PasswordNeeded as needed:
            state["session"] = needed.session
            state["password"] = True
            await self._logins.update(login_id, self._encrypt(state))
            return LoginStep(login_id, "password", hint=needed.hint or None)
        return await self._finish(user, login_id, state, session, me)

    async def password(self, user: User, login_id: str, password: str) -> LoginStep:
        """Check the 2FA password after the code.

        Raises:
            NotFoundError: No such login of the user, it is over, or the code was not entered (404).
            ValidationFailedError: Wrong password (422).
            DuplicateAccountError: The account is connected already (409).
            TelegramWaitError: Telegram asks to wait (429).
            CredentialCheckUnavailableError: Telegram is unavailable (503).
        """
        state = await self._state(user, login_id)
        if not state.get("password"):
            raise NotFoundError("Сначала введите код из Telegram.")
        session, me = await self._step(
            self._telegram.check_password(
                state["api_id"], state["api_hash"], state["session"], password
            ),
            "password",
        )
        return await self._finish(user, login_id, state, session, me)

    async def cancel(self, user: User, login_id: str) -> None:
        """Forget a login the user abandoned (the code is no longer accepted)."""
        try:
            await self._state(user, login_id)
        except NotFoundError:
            return
        await self._logins.delete(login_id)

    async def _finish(
        self, user: User, login_id: str, state: dict[str, Any], session: str, me: AccountMe
    ) -> LoginStep:
        """Save the account as a credential; a duplicate ends the new session in Telegram."""
        await self._logins.delete(login_id)
        spec = self._types.get(TELEGRAM_USER_CREDENTIAL)
        if spec is None:  # the registry always has it
            raise NotFoundError("Тип подключения не найден.")
        data = TelegramUserData(
            api_id=state["api_id"],
            api_hash=SecretStr(state["api_hash"]),
            session=SecretStr(session),
            user_id=me.user_id,
        )
        group_id = UUID(state["group_id"]) if state.get("group_id") else None
        name = state["name"] or (f"@{me.username}" if me.username else me.first_name)
        try:
            row = await self._credentials.save_checked(user, spec, name, data, group_id)
        except DuplicateAccountError:
            await self._telegram.log_out(state["api_id"], state["api_hash"], session)
            raise
        logger.info(
            "Telegram account connected.",
            extra={"context": {"credential_id": str(row.id), "user_id": str(user.id)}},
        )
        return LoginStep(login_id, "done", credential=row)

    async def _state(self, user: User, login_id: str) -> dict[str, Any]:
        """State of a login of the user.

        Raises:
            NotFoundError: No such login of the user, or it is over (404).
        """
        expired = NotFoundError("Время на вход истекло. Начните подключение заново.")
        raw = await self._logins.get(login_id)
        if raw is None:
            raise expired
        try:
            state: dict[str, Any] = self._box.decrypt(raw.encode())
        except SecretDecryptError as error:
            raise expired from error
        if state.get("owner_id") != str(user.id):
            raise expired
        return state

    def _encrypt(self, state: dict[str, Any]) -> str:
        return self._box.encrypt(state).decode()

    @staticmethod
    async def _step(action: Any, field: str) -> Any:
        """Run a step; errors of Telegram become answers of the API.

        Raises:
            ValidationFailedError: Telegram rejected the step (422), the text names the field.
            TelegramWaitError: Telegram asks to wait (429).
            CredentialCheckUnavailableError: Telegram is unavailable (503).
        """
        try:
            return await action
        except FatalError as error:
            raise ValidationFailedError(
                [{"loc": ["body", field], "msg": error.message, "type": "telegram.rejected"}],
                error.message,
            ) from error
        except RetryableError as error:
            if error.retry_after:
                raise TelegramWaitError(
                    f"Telegram просит подождать {int(error.retry_after)} с перед следующей "
                    "попыткой."
                ) from error
            raise CredentialCheckUnavailableError from error
        except ValidationError as error:  # an impossible answer of Telegram
            raise CredentialCheckUnavailableError from error
