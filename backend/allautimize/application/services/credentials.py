"""Credentials of users: bots and service accounts.

Secrets are encrypted before they reach the database and are never returned or logged.
The API decrypts a secret only for ``POST /credentials/{id}/test``; runs decrypt them in
the executor (stage 7).
"""

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError
from starlette import status

from allautimize.application.blocks.base import FatalError, RetryableError, validation_message
from allautimize.application.blocks.credential_kinds import (
    AMOCRM_CREDENTIAL,
    API_KEY_CREDENTIAL,
    BITRIX24_CREDENTIAL,
    EMAIL_CREDENTIAL,
    ETHERSCAN_CREDENTIAL,
    JIRA_CREDENTIAL,
    METRIKA_CREDENTIAL,
    NOTION_CREDENTIAL,
    TONAPI_CREDENTIAL,
    TRONSCAN_CREDENTIAL,
    accepted_types,
)
from allautimize.application.blocks.google_sheets.base import spreadsheet_id_of
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_BOT_CREDENTIAL,
    TELEGRAM_USER_CREDENTIAL,
)
from allautimize.application.clients.credential_checks import (
    CredentialChecker,
    openrouter_message,
    telegram_bot_message,
    telegram_user_message,
)
from allautimize.application.clients.google_sheets import GoogleSheetsClient
from allautimize.application.clients.login_bot import LoginBotNotifier
from allautimize.application.models.db.archive import AddAuditCommand
from allautimize.application.models.db.credentials import (
    CreateCredentialCommand,
    Credential,
    CredentialUsage,
)
from allautimize.application.models.db.groups import GroupRole
from allautimize.application.models.db.users import User
from allautimize.application.models.messages.control import ControlEvent, ControlMessage
from allautimize.application.repositories.postgresql.archive import AuditRepository
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.credentials import CredentialRepository
from allautimize.application.repositories.postgresql.groups import GroupRepository
from allautimize.application.repositories.postgresql.users import UserRepository
from allautimize.application.repositories.rabbitmq.publishers import ControlPublisher
from allautimize.application.services.access import AccessService, Need
from allautimize.application.services.credential_types import (
    GOOGLE_SERVICE_ACCOUNT_CREDENTIAL,
    OPENROUTER_CREDENTIAL,
    CredentialTypeRegistry,
    CredentialTypeSpec,
    GoogleServiceAccountData,
    OpenRouterData,
    TelegramBotData,
    TelegramUserData,
)
from allautimize.core.logger import get_logger
from allautimize.core.models.base import BaseAPIException
from allautimize.core.models.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationFailedError,
)
from allautimize.core.models.exceptions.repository import EmptyResult, UniqueViolation
from allautimize.infrastructure.crypto import SecretBox, SecretDecryptError

__all__ = [
    "CredentialService",
    "CredentialInfo",
    "CredentialCheckUnavailableError",
    "DuplicateBotError",
    "DuplicateAccountError",
]

logger = get_logger(__name__)

#: frozenset[str]: Credentials of services checked by ``CredentialChecker.integration_info``.
_SERVICE_TYPES = frozenset(
    {
        API_KEY_CREDENTIAL,
        EMAIL_CREDENTIAL,
        BITRIX24_CREDENTIAL,
        NOTION_CREDENTIAL,
        AMOCRM_CREDENTIAL,
        JIRA_CREDENTIAL,
        METRIKA_CREDENTIAL,
        TRONSCAN_CREDENTIAL,
        TONAPI_CREDENTIAL,
        ETHERSCAN_CREDENTIAL,
    }
)


class DuplicateBotError(ConflictError):
    """Р2: the bot is already connected (one bot can be polled by one place only)."""

    message = (
        "Этот бот уже подключён в AutoFlow. Один бот можно подключить только один раз: "
        "используйте существующее подключение или сначала удалите его."
    )


class DuplicateAccountError(ConflictError):
    """The Telegram account is already connected (its messages would start runs twice)."""

    message = (
        "Этот аккаунт Telegram уже подключён в AutoFlow. Используйте существующее подключение "
        "или сначала удалите его."
    )


class CredentialCheckUnavailableError(BaseAPIException):
    """The external service did not answer the check."""

    message = "Не удалось проверить подключение: сервис недоступен. Попробуйте позже."
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"


@dataclass(frozen=True)
class CredentialInfo:
    """Live check of a credential and what its service tells about it (no secret).

    Attributes:
        type: Type of the credential.
        checked_at: When it was checked.
        ok: The service accepts the secret.
        message: Text for the user, as in ``test``.
        details: Fields of the type; on a failed check — what is known without the service.
    """

    type: str
    checked_at: datetime
    ok: bool
    message: str
    details: dict[str, Any] = field(default_factory=dict)


class CredentialService:
    """Personal credentials are visible only to their owner (an admin too sees only theirs).

    Credentials of a group belong to the owner of the group: members see them (names, types,
    details) and choose them in blocks; only the owner adds, checks and deletes them. The
    values of secrets are never given to anybody.
    """

    def __init__(
        self,
        credentials: CredentialRepository,
        box: SecretBox,
        types: CredentialTypeRegistry,
        checker: CredentialChecker,
        sheets: GoogleSheetsClient,
        groups: GroupRepository,
        access: AccessService,
        automations: AutomationRepository,
        users: UserRepository,
        audit: AuditRepository,
        notifier: LoginBotNotifier,
        control: ControlPublisher,
    ) -> None:
        """Init service.

        Args:
            credentials: Credentials repository.
            box: Encryption of secrets.
            types: Known types of credentials.
            checker: Live checks in the external services.
            sheets: Google Sheets on behalf of a service account.
            groups: Groups (credentials of a group belong to its owner, members see them).
            access: Roles on automations (credentials of an automation for its editors).
            automations: Automations (moved into a group together with a gifted key).
            users: Users (a key gifted to a person by @username).
            audit: Journal of actions.
            notifier: Login bot (the receiver of a gift is told).
            control: Tells executors to stop automations using a deleted credential.
        """
        self._credentials = credentials
        self._box = box
        self._types = types
        self._checker = checker
        self._sheets = sheets
        self._groups = groups
        self._access = access
        self._automations = automations
        self._users = users
        self._audit = audit
        self._notifier = notifier
        self._control = control

    def list_types(self) -> list[CredentialTypeSpec]:
        """Types of credentials and their forms."""
        return self._types.all()

    async def list_for_user(
        self,
        user: User,
        type_: str | None,
        group_id: UUID | None = None,
        automation_id: UUID | None = None,
    ) -> list[Credential]:
        """Personal credentials of the user or of a group of his, newest first.

        With ``automation_id`` — the credentials that automation may use (its group's, or its
        owner's personal ones): an admin in admin mode editing another person's automation picks
        the owner's credentials by name, their values stay hidden (ТЗ «удобство», п. 2).

        Raises:
            EmptyResult: The user is not in the group / does not see the automation (404).
        """
        # A field of the type «telegram» lists bots and accounts.
        types = sorted(accepted_types(type_)) if type_ else None
        if automation_id is not None:
            row = await self._access.automation(user, automation_id, Need.READ)
            return await self._credentials.list_for_owner(row.owner_id, types, row.group_id)
        if group_id is not None and await self._groups.role_of(group_id, user.id) is None:
            raise EmptyResult
        return await self._credentials.list_for_owner(user.id, types, group_id)

    async def transfer(
        self,
        user: User,
        credential_id: UUID,
        group_id: UUID | None,
        username: str | None,
        automation_ids: list[UUID],
    ) -> None:
        """Подарить подключение группе или человеку — без согласия получателя (ТЗ «удобство», п. 4).

        Дарит владелец (у подключения группы — её владелец). Включённые автоматизации, которые
        потеряют ключ, мешают передаче. Выключенные личные автоматизации из ``automation_ids``
        переезжают в группу вместе с ключом.

        Raises:
            ForbiddenError: Не владелец ключа, или в группе только наблюдатель (403).
            NotFoundError: Нет такого активного пользователя (404).
            ConflictError: Ключ уже там, или его используют включённые автоматизации (409).
            ValidationFailedError: Не указано, кому (422).
        """
        row = await self._allowed(user, credential_id, need_owner=True)
        new_owner, new_group, receiver, where = await self._gift_target(
            user, row, group_id, username
        )
        if new_group is None:
            automation_ids = []  # переезжать вместе можно только в группу
        usages = await self._credentials.list_usages(credential_id, row.owner_id)
        moving = {a for a in automation_ids if any(u.automation_id == a for u in usages)}
        busy = [u.name for u in usages if u.status == "active" and u.automation_id not in moving]
        if busy:
            raise ConflictError(
                "Сначала выключите автоматизации: " + ", ".join(f"«{n}»" for n in busy)
            )
        await self._credentials.transfer(credential_id, new_owner, new_group)
        if moving and new_group is not None:
            personal = await self._credentials.list_for_owner(user.id)
            mapping: dict[str, str | None] = {str(c.id): None for c in personal}
            mapping[str(credential_id)] = str(credential_id)
            for automation_id in moving:
                await self._access.automation(user, automation_id, Need.OWN)
                await self._automations.move_to_group(automation_id, new_group, mapping)
        await self._audit.add(
            AddAuditCommand(
                actor_id=user.id,
                action="credential.transfer",
                object_type="credential",
                object_id=str(credential_id),
                group_id=new_group or row.group_id,
                details={"name": row.name, "to": where, "moved": len(moving)},
            )
        )
        if receiver != user.id:
            to = await self._users.get(receiver)
            whom = where if new_group else "вам"
            text = f"🎁 {user.name} передал(а) подключение «{row.name}» {whom}."
            await self._notifier.send(to.telegram_id, text)
        logger.info(
            "Credential transferred.",
            extra={"context": {"credential_id": str(credential_id), "user_id": str(user.id)}},
        )

    async def create(
        self,
        user: User,
        type_: str,
        name: str,
        data: dict[str, Any],
        group_id: UUID | None = None,
    ) -> Credential:
        """Check the secret in the external service, encrypt and save it.

        In a group only its owner adds credentials (they are his).

        Raises:
            EmptyResult: The user is not in the group (404).
            ForbiddenError: Not the owner of the group (403).
            ValidationFailedError: Unknown type, wrong fields, or the service rejects
                the secret (422).
            CredentialCheckUnavailableError: The service did not answer (503).
        """
        if group_id is not None:
            await self._require_group(user, group_id, need_owner=True)
        spec = self._types.get(type_)
        if spec is None:
            raise ValidationFailedError(
                [{"loc": ["body", "type"], "msg": "Неизвестный тип подключения", "type": "enum"}]
            )
        if spec.login:
            raise ValidationFailedError(
                [
                    {
                        "loc": ["body", "type"],
                        "msg": "Этот тип подключается входом по коду",
                        "type": "credential.login",
                    }
                ]
            )
        parsed = self._parse(spec, data, ["body", "data"])
        try:
            await self._check(spec, parsed)
        except FatalError as error:
            raise ValidationFailedError(
                [{"loc": ["body", "data"], "msg": error.message, "type": "credential.rejected"}],
                error.message,
            ) from error
        except RetryableError as error:
            raise CredentialCheckUnavailableError from error
        return await self.save_checked(user, spec, name, parsed, group_id)

    async def require_group_owner(self, user: User, group_id: UUID | None) -> None:
        """In a group only its owner adds credentials (before a login by code starts).

        Raises:
            EmptyResult: The user is not in the group (404).
            ForbiddenError: Not the owner of the group (403).
        """
        if group_id is not None:
            await self._require_group(user, group_id, need_owner=True)

    async def save_checked(
        self,
        user: User,
        spec: CredentialTypeSpec,
        name: str,
        parsed: BaseModel,
        group_id: UUID | None,
    ) -> Credential:
        """Encrypt and save a secret the service has accepted.

        Raises:
            DuplicateBotError: The bot is connected already (409).
            DuplicateAccountError: The account is connected already (409).
        """
        try:
            row = await self._credentials.create(
                CreateCredentialCommand(
                    owner_id=user.id,
                    type=spec.type,
                    name=name,
                    data_encrypted=self._box.encrypt(self._plain(parsed)),
                    secret_hash=self._secret_hash(parsed),
                    group_id=group_id,
                )
            )
        except UniqueViolation as error:
            if isinstance(parsed, TelegramUserData):
                raise DuplicateAccountError from error
            raise DuplicateBotError from error
        logger.info(
            "Credential created.",
            extra={
                "context": {"credential_id": str(row.id), "type": row.type, "user_id": str(user.id)}
            },
        )
        return row

    async def delete(self, user: User, credential_id: UUID) -> None:
        """Delete a credential, clear draft references and stop affected automations.

        Raises:
            EmptyResult: No such credential of the user (404).
        """
        row = await self._allowed(user, credential_id, need_owner=True)
        secret = None
        if row.type == TELEGRAM_USER_CREDENTIAL:
            secret = await self._credentials.get_secret(credential_id, row.owner_id)
        deactivated = await self._credentials.soft_delete(credential_id, row.owner_id)
        for automation_id, owner_id in deactivated:
            try:
                await self._control.publish(
                    ControlMessage(
                        event=ControlEvent.DEACTIVATED,
                        automation_id=automation_id,
                        owner_id=owner_id,
                    )
                )
            except Exception:  # publish boundary: executor reconciliation reads the DB state
                logger.warning(
                    "Credential deletion control message is not published.",
                    extra={"context": {"automation_id": str(automation_id)}},
                    exc_info=True,
                )
        if secret is not None:
            await self._log_out(secret.data_encrypted)
        logger.info(
            "Credential deleted.",
            extra={"context": {"credential_id": str(credential_id), "user_id": str(user.id)}},
        )

    async def test(self, user: User, credential_id: UUID) -> tuple[bool, str]:
        """Check that the saved secret still works.

        Returns:
            Whether it works, and a text for the user.

        Raises:
            EmptyResult: No such credential of the user (404).
            ForbiddenError: A credential of a group and the user is not its owner (403).
        """
        row = await self._allowed(user, credential_id, need_owner=True)
        secret = await self._credentials.get_secret(credential_id, row.owner_id)
        spec = self._types.get(secret.type)
        if spec is None:
            return False, "Неизвестный тип подключения"
        try:
            parsed = spec.data_model.model_validate(self._box.decrypt(secret.data_encrypted))
            return True, await self._check(spec, parsed)
        except FatalError as error:
            return False, error.message
        except RetryableError as error:
            return False, f"Не удалось проверить: {error.message}"
        except SecretDecryptError:
            logger.error(
                "Credential secret cannot be decrypted: CREDENTIALS_KEY differs.",
                extra={"context": {"credential_id": str(credential_id)}},
            )
            return False, "Секрет не расшифровывается: подключение нужно создать заново"

    async def info(self, user: User, credential_id: UUID) -> CredentialInfo:
        """Check the secret now and get the details of its type.

        Raises:
            EmptyResult: No such credential of the user (404).
        """
        row = await self._allowed(user, credential_id)
        secret = await self._credentials.get_secret(credential_id, row.owner_id)
        now = datetime.now(UTC)
        spec = self._types.get(secret.type)
        if spec is None:
            return CredentialInfo(secret.type, now, False, "Неизвестный тип подключения")
        details: dict[str, Any] = {}
        try:
            data = spec.data_model.model_validate(self._box.decrypt(secret.data_encrypted))
            if isinstance(data, GoogleServiceAccountData):
                key = data.key()
                # Known without Google: shown even if the check fails.
                details = {
                    "client_email": key.get("client_email"),
                    "project_id": key.get("project_id"),
                }
            message, found = await self._live(spec, data)
            return CredentialInfo(secret.type, now, True, message, found or details)
        except FatalError as error:
            return CredentialInfo(secret.type, now, False, error.message, details)
        except RetryableError as error:
            return CredentialInfo(
                secret.type, now, False, f"Не удалось проверить: {error.message}", details
            )
        except SecretDecryptError:
            logger.error(
                "Credential secret cannot be decrypted: CREDENTIALS_KEY differs.",
                extra={"context": {"credential_id": str(credential_id)}},
            )
            return CredentialInfo(
                secret.type,
                now,
                False,
                "Секрет не расшифровывается: подключение нужно создать заново",
            )

    async def _live(self, spec: CredentialTypeSpec, data: BaseModel) -> tuple[str, dict[str, Any]]:
        """Check a secret in its service: one request is both the check and the details.

        Raises:
            FatalError: The service rejects the secret.
            RetryableError: The service did not answer.
        """
        if isinstance(data, TelegramBotData):
            details = await self._checker.telegram_bot_details(data.token.get_secret_value())
            return telegram_bot_message(details), details
        if isinstance(data, OpenRouterData):
            details = await self._checker.openrouter_details(data.api_key.get_secret_value())
            return openrouter_message(details), details
        if isinstance(data, TelegramUserData):
            details = await self._checker.telegram_user_details(
                data.api_id, data.api_hash.get_secret_value(), data.session.get_secret_value()
            )
            return telegram_user_message(details), details
        if spec.type in _SERVICE_TYPES:
            return await self._checker.integration_info(spec.type, self._plain(data))
        return await self._check(spec, data), {}

    async def check_sheet(
        self, user: User, credential_id: UUID, spreadsheet: str
    ) -> tuple[bool, str | None, str]:
        """Whether the service account opens the spreadsheet (link or id).

        Returns:
            Whether it opens, the title of the spreadsheet, a text for the user.

        Raises:
            EmptyResult: No such credential of the user (404).
        """
        row = await self._allowed(user, credential_id)
        secret = await self._credentials.get_secret(credential_id, row.owner_id)
        if secret.type != GOOGLE_SERVICE_ACCOUNT_CREDENTIAL:
            return False, None, "Это не подключение Google"
        try:
            spreadsheet_id = spreadsheet_id_of(spreadsheet)
        except ValueError as error:
            return False, None, str(error)
        try:
            key = GoogleServiceAccountData.model_validate(
                self._box.decrypt(secret.data_encrypted)
            ).key()
            title = await self._sheets.spreadsheet_title(key, spreadsheet_id)
        except FatalError as error:
            return False, None, error.message
        except RetryableError as error:
            return False, None, f"Не удалось проверить: {error.message}"
        except SecretDecryptError:
            return False, None, "Секрет не расшифровывается: подключение нужно создать заново"
        # Sheets API без Drive не говорит, редактор ли аккаунт: запись проверится при запуске.
        return (
            True,
            title,
            f"Доступ есть: «{title}». Для записи у аккаунта должна быть роль «Редактор».",
        )

    async def options(
        self, user: User, credential_id: UUID, kind: str, parent: str
    ) -> tuple[list[dict[str, str]], str | None]:
        """A list of the service of a credential for a field of a block (stages, databases…).

        Lists of the same credential and kind are the same for everyone who may see it.

        Returns:
            The options and the error text (empty list) if the service did not give them.

        Raises:
            EmptyResult: No such credential of the user (404).
        """
        row = await self._allowed(user, credential_id)
        secret = await self._credentials.get_secret(credential_id, row.owner_id)
        spec = self._types.get(secret.type)
        if spec is None:
            return [], "Неизвестный тип подключения"
        try:
            data = spec.data_model.model_validate(self._box.decrypt(secret.data_encrypted))
            found = await self._checker.options(secret.type, self._plain(data), kind, parent)
        except FatalError as error:
            return [], error.message
        except RetryableError as error:
            return [], f"Не удалось получить список: {error.message}"
        except (SecretDecryptError, ValidationError):
            return [], "Секрет не расшифровывается: подключение нужно создать заново"
        return found[:500], None

    async def usages(self, user: User, credential_id: UUID) -> list[CredentialUsage]:
        """Automations that use the credential (draft or running version), newest first.

        Raises:
            EmptyResult: No such credential of the user (404).
        """
        row = await self._allowed(user, credential_id)
        return await self._credentials.list_usages(credential_id, row.owner_id)

    async def _gift_target(
        self, user: User, row: Credential, group_id: UUID | None, username: str | None
    ) -> tuple[UUID, UUID | None, UUID, str]:
        """Кому дарим: новый владелец, группа, кому сообщить, как назвать получателя."""
        if group_id is not None:
            role = await self._groups.role_of(group_id, user.id)
            if role is None:
                raise EmptyResult
            if role == GroupRole.VIEWER:
                raise ForbiddenError("Наблюдатель не может добавлять подключения в группу.")
            if row.group_id == group_id:
                raise ConflictError("Подключение уже в этой группе.")
            group = await self._groups.get(group_id, user.id)
            return group.owner_id, group_id, group.owner_id, f"в группу «{group.name}»"
        if username:
            target = await self._users.find_by_username(username)
            if target is None:
                raise NotFoundError("Нет активного пользователя с таким @username.")
            if target.id == row.owner_id and row.group_id is None:
                raise ConflictError("Подключение и так у этого человека.")
            return target.id, None, target.id, target.name
        raise ValidationFailedError(
            [{"loc": ["body"], "msg": "Укажите группу или @username", "type": "missing"}],
            "Укажите, кому передать подключение.",
        )

    async def _allowed(
        self, user: User, credential_id: UUID, need_owner: bool = False
    ) -> Credential:
        """The credential if the user may see it (or change it, with ``need_owner``).

        Raises:
            EmptyResult: Not the user's and not of a group of his (404).
            ForbiddenError: Of a group, the action is the owner's, the user is not him (403).
        """
        row = await self._credentials.get_any(credential_id)
        if row.group_id is None:
            if row.owner_id != user.id:
                raise EmptyResult
            return row
        await self._require_group(user, row.group_id, need_owner)
        return row

    async def _require_group(self, user: User, group_id: UUID, need_owner: bool) -> None:
        role = await self._groups.role_of(group_id, user.id)
        if role is None:
            raise EmptyResult
        if need_owner and role != GroupRole.OWNER:
            raise ForbiddenError("Подключения группы добавляет, проверяет и удаляет её владелец.")

    async def backfill_secret_hashes(self) -> None:
        """Fill ``secret_hash`` of bots created before migration 0007 (on API start).

        A duplicate among old credentials keeps an empty hash and is logged: the first
        credential of the bot stays protected, the owner of the second one decides.
        """
        for secret in await self._credentials.list_without_hash(TELEGRAM_BOT_CREDENTIAL):
            context = {"credential_id": str(secret.id), "user_id": str(secret.owner_id)}
            try:
                data = TelegramBotData.model_validate(self._box.decrypt(secret.data_encrypted))
            except (SecretDecryptError, ValidationError):
                logger.warning(
                    "Credential secret is not readable, no hash.", extra={"context": context}
                )
                continue
            secret_hash = self._secret_hash(data)
            if secret_hash is None:
                continue
            try:
                await self._credentials.set_secret_hash(secret.id, secret_hash)
            except UniqueViolation:
                logger.warning(
                    "The same bot is connected twice; the newer credential has no hash.",
                    extra={"context": context},
                )

    # ── helpers ──

    async def _log_out(self, data_encrypted: bytes) -> None:
        """End the session of a deleted account in Telegram: nobody can use it any more."""
        try:
            data = TelegramUserData.model_validate(self._box.decrypt(data_encrypted))
        except (SecretDecryptError, ValidationError):
            return
        await self._checker.log_out_telegram_user(
            data.api_id, data.api_hash.get_secret_value(), data.session.get_secret_value()
        )

    @staticmethod
    def _secret_hash(data: BaseModel) -> str | None:
        """SHA-256 of the bot token or of the account id: one bot or account is connected once.

        ``None`` for other types.
        """
        if isinstance(data, TelegramBotData):
            return hashlib.sha256(data.token.get_secret_value().encode()).hexdigest()
        if isinstance(data, TelegramUserData):
            return hashlib.sha256(f"{TELEGRAM_USER_CREDENTIAL}:{data.user_id}".encode()).hexdigest()
        return None

    @staticmethod
    def _parse(spec: CredentialTypeSpec, data: dict[str, Any], loc: list[str]) -> BaseModel:
        """Secret fields by the model of the type.

        Raises:
            ValidationFailedError: Wrong fields (422); input values are not echoed back.
        """
        try:
            return spec.data_model.model_validate(data)
        except ValidationError as error:
            details = [
                {"loc": [*loc, *item["loc"]], "msg": validation_message(item), "type": item["type"]}
                for item in error.errors()
            ]
            raise ValidationFailedError(details) from error

    async def _check(self, spec: CredentialTypeSpec, data: BaseModel) -> str:
        """Live check of the secret by its type.

        Raises:
            FatalError: The service rejects the secret.
            RetryableError: The service did not answer.
        """
        if spec.type == TELEGRAM_BOT_CREDENTIAL and isinstance(data, TelegramBotData):
            return await self._checker.check_telegram_bot(data.token.get_secret_value())
        if spec.type == GOOGLE_SERVICE_ACCOUNT_CREDENTIAL and isinstance(
            data, GoogleServiceAccountData
        ):
            return await self._checker.check_google_service_account(data.key())
        if spec.type == OPENROUTER_CREDENTIAL and isinstance(data, OpenRouterData):
            return await self._checker.check_openrouter(data.api_key.get_secret_value())
        if spec.type == TELEGRAM_USER_CREDENTIAL and isinstance(data, TelegramUserData):
            details = await self._checker.telegram_user_details(
                data.api_id, data.api_hash.get_secret_value(), data.session.get_secret_value()
            )
            return telegram_user_message(details)
        if spec.type in _SERVICE_TYPES:
            message, _ = await self._checker.integration_info(spec.type, self._plain(data))
            return message
        raise FatalError("Проверка этого типа подключения не поддерживается")

    @staticmethod
    def _plain(data: BaseModel) -> dict[str, Any]:
        """Secret fields with revealed values, for encryption only."""
        return {
            name: value.get_secret_value() if hasattr(value, "get_secret_value") else value
            for name, value in data
        }
