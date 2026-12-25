"""Context of a run: what blocks may use (protocol ``ExecutionContext`` of ``blocks/base.py``).

Credentials are looked up only among those of the automation owner (CLAUDE.md §8), so a
schema cannot use a bot of another user even with its id.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from aiogram import Bot
from pydantic import ValidationError

from allautimize.application.blocks.ai.ask import is_model_id
from allautimize.application.blocks.base import (
    AiClient,
    AiReply,
    BrowserRunner,
    ChainExplorer,
    FatalError,
    HttpClient,
    HttpReply,
    MailClient,
    OutgoingMail,
    RetryableError,
    SheetsClient,
    TelegramClient,
    ValuesStore,
)
from allautimize.application.blocks.credential_kinds import EMAIL_CREDENTIAL, fits
from allautimize.application.blocks.flow.call import CALL_DEPTH, CALL_TRIGGER, MAX_CALL_DEPTH
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_BOT_CREDENTIAL,
    TELEGRAM_CREDENTIAL,
    TELEGRAM_USER_CREDENTIAL,
)
from allautimize.application.clients.bot import TelegramBotClient, TelegramBots
from allautimize.application.clients.google_sheets import GoogleSheetsClient
from allautimize.application.clients.mail import MailBox
from allautimize.application.clients.mail import MailClient as MailService
from allautimize.application.clients.openrouter import OpenRouterClient
from allautimize.application.clients.safe_http import SafeHttp
from allautimize.application.clients.telegram_user import TelegramAccounts, TelegramUserClient
from allautimize.application.executor.browser import BoundBrowser, BrowserClient
from allautimize.application.executor.explorers import ExplorerClients, explorer_of
from allautimize.application.executor.run_starter import RunStarter
from allautimize.application.models.app.crypto import Network
from allautimize.application.models.db.ai_usage import AddAiUsageCommand
from allautimize.application.models.db.credentials import CredentialSecret
from allautimize.application.models.db.executions import Execution
from allautimize.application.repositories.postgresql.ai_usage import AiUsageRepository
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.credentials import CredentialRepository
from allautimize.application.repositories.postgresql.node_states import NodeStateRepository
from allautimize.application.repositories.postgresql.telegram_peers import TelegramPeerRepository
from allautimize.application.repositories.postgresql.values import ValuesRepository
from allautimize.application.repositories.redis.ai_quota import AiQuota
from allautimize.application.repositories.redis.rate_limiter import RateLimiter
from allautimize.application.repositories.redis.screenshots import ScreenshotStore, shot_run
from allautimize.application.services.credential_types import (
    GOOGLE_SERVICE_ACCOUNT_CREDENTIAL,
    OPENROUTER_CREDENTIAL,
    GoogleServiceAccountData,
    OpenRouterData,
    TelegramBotData,
    TelegramUserData,
    default_credential_types,
)
from allautimize.core.logger import get_logger
from allautimize.core.models.exceptions.repository import DriverError, EmptyResult
from allautimize.core.settings import settings
from allautimize.infrastructure.crypto import SecretBox, SecretDecryptError

__all__ = [
    "RunContext",
    "BoundTelegramBot",
    "BoundTelegramAccount",
    "BoundSheets",
    "LimitedAi",
    "CredentialSecrets",
]

logger = get_logger(__name__)

#: dict[str, str]: Titles of the credential types in errors.
_TYPE_TITLES = {
    TELEGRAM_BOT_CREDENTIAL: "Telegram-бот",
    TELEGRAM_USER_CREDENTIAL: "Telegram-аккаунт",
    TELEGRAM_CREDENTIAL: "Telegram-бот или аккаунт",
    GOOGLE_SERVICE_ACCOUNT_CREDENTIAL: "Google (сервисный аккаунт)",
    OPENROUTER_CREDENTIAL: "OpenRouter",
}
#: str: Text for the user when a secret cannot be read.
_UNREADABLE = "Секрет подключения не читается: создайте подключение заново"


class CredentialSecrets:
    """Decrypted secrets of credentials of an owner: bot tokens, Google keys.

    ``Scope.REQUEST``: uses the credentials repository of a task or of a worker iteration.
    """

    def __init__(self, credentials: CredentialRepository, box: SecretBox) -> None:
        """Init.

        Args:
            credentials: Credentials repository.
            box: Decryption of secrets.
        """
        self._credentials = credentials
        self._box = box

    async def telegram_token(self, credential_id: UUID, owner_id: UUID) -> str:
        """Token of a bot credential of the owner.

        Raises:
            FatalError: No such credential of the owner, it is not a bot, or its secret
                cannot be read.
        """
        secret = await self._secret(credential_id, owner_id, TELEGRAM_BOT_CREDENTIAL)
        try:
            data = TelegramBotData.model_validate(self._box.decrypt(secret.data_encrypted))
        except (SecretDecryptError, ValidationError) as error:
            raise FatalError(_UNREADABLE) from error
        return data.token.get_secret_value()

    async def telegram(self, credential_id: UUID, owner_id: UUID) -> str | TelegramUserData:
        """Token of a bot credential, or the session of an account credential of the owner.

        Raises:
            FatalError: No such credential of the owner, it is not Telegram, or its secret
                cannot be read.
        """
        secret = await self._secret(credential_id, owner_id, TELEGRAM_CREDENTIAL)
        try:
            plain = self._box.decrypt(secret.data_encrypted)
            if secret.type == TELEGRAM_USER_CREDENTIAL:
                return TelegramUserData.model_validate(plain)
            return TelegramBotData.model_validate(plain).token.get_secret_value()
        except (SecretDecryptError, ValidationError) as error:
            raise FatalError(_UNREADABLE) from error

    async def data(self, credential_id: UUID, owner_id: UUID, type_: str) -> dict[str, Any]:
        """Secret fields of a credential of the owner of the given type, checked by its model.

        Raises:
            FatalError: No such credential of the owner, another type, or unreadable.
        """
        spec = default_credential_types().get(type_)
        if spec is None:
            raise FatalError(f"Неизвестный тип подключения: {type_}")
        secret = await self._secret(credential_id, owner_id, type_)
        try:
            model = spec.data_model.model_validate(self._box.decrypt(secret.data_encrypted))
        except (SecretDecryptError, ValidationError) as error:
            raise FatalError(_UNREADABLE) from error
        return {
            name: value.get_secret_value() if hasattr(value, "get_secret_value") else value
            for name, value in model
        }

    async def google_key(self, credential_id: UUID, owner_id: UUID) -> dict[str, Any]:
        """JSON key of a Google service account credential of the owner.

        Raises:
            FatalError: No such credential of the owner, it is not a service account, or its
                secret cannot be read.
        """
        secret = await self._secret(credential_id, owner_id, GOOGLE_SERVICE_ACCOUNT_CREDENTIAL)
        try:
            data = GoogleServiceAccountData.model_validate(self._box.decrypt(secret.data_encrypted))
        except (SecretDecryptError, ValidationError) as error:
            raise FatalError(_UNREADABLE) from error
        return data.key()

    async def openrouter_key(self, credential_id: UUID, owner_id: UUID) -> str:
        """API key of an OpenRouter credential of the owner.

        Raises:
            FatalError: No such credential of the owner, it is not OpenRouter, or its secret
                cannot be read.
        """
        secret = await self._secret(credential_id, owner_id, OPENROUTER_CREDENTIAL)
        try:
            data = OpenRouterData.model_validate(self._box.decrypt(secret.data_encrypted))
        except (SecretDecryptError, ValidationError) as error:
            raise FatalError(_UNREADABLE) from error
        return data.api_key.get_secret_value()

    async def _secret(self, credential_id: UUID, owner_id: UUID, type_: str) -> CredentialSecret:
        """Encrypted secret of a credential of the owner of the given type.

        Raises:
            FatalError: No such credential of the owner, or it is of another type.
        """
        try:
            secret = await self._credentials.get_secret(credential_id, owner_id)
        except EmptyResult as error:
            raise FatalError("Подключение не найдено: оно удалено или чужое") from error
        if not fits(type_, secret.type):
            raise FatalError(f"Подключение другого типа: нужно «{_TYPE_TITLES.get(type_, type_)}»")
        return secret


class BoundTelegramBot:
    """Bot of a credential bound to the client: :class:`TelegramClient` for blocks.

    Sends keep to the limits of Telegram (stage 13), shared by all executor instances: about
    30 messages a second per bot, 1 a second per chat and 20 a minute per group. A send waits
    for a slot up to :attr:`MAX_WAIT` seconds, then fails as temporary.
    """

    #: float: Longest wait for a free slot, seconds.
    MAX_WAIT = 15.0

    def __init__(
        self,
        client: TelegramBotClient,
        bot: Bot,
        limiter: RateLimiter,
        peers: TelegramPeerRepository | None = None,
        credential_id: UUID | None = None,
    ) -> None:
        """Init bound bot.

        Args:
            client: Functions of the bots.
            bot: Bot of the credential.
            limiter: Rate limits in Redis.
            peers: People the bot saw (``@username`` → id).
            credential_id: The credential of the bot.
        """
        self._client = client
        self._bot = bot
        self._limiter = limiter
        self._peers = peers
        self._credential_id = credential_id

    async def user_chat(self, username: str) -> int | str:
        """Id of a person by ``@username`` among the people who wrote to the bot.

        The Bot API does not find people by name, and a bot may write only to those who
        started a dialog with it.

        Raises:
            FatalError: The bot has not seen such a person.
        """
        name = username.lstrip("@")
        peer = None
        if self._peers is not None and self._credential_id is not None:
            peer = await self._peers.by_username(self._credential_id, name)
        if peer is None:
            raise FatalError(
                f"Бот не знает @{name}: человек должен сначала написать боту (нажать «Старт»)"
            )
        return peer.user_id

    async def history(
        self,
        chat_id: int | str,
        since: datetime,
        limit: int,
        until: datetime | None = None,
        thread_id: int = 0,
    ) -> list[dict[str, Any]]:
        """A bot does not read history.

        Raises:
            FatalError: Always.
        """
        raise FatalError(
            "Историю чата читает только аккаунт Telegram: бот видит лишь новые сообщения"
        )

    async def ring(self, person: int | str, seconds: int) -> bool:
        """A bot does not call.

        Raises:
            FatalError: Always.
        """
        raise FatalError("Звонит только аккаунт Telegram: бот звонить не умеет")

    async def chat_members(self, chat_id: int | str, limit: int) -> list[dict[str, Any]]:
        """A bot does not list members.

        Raises:
            FatalError: Always.
        """
        raise FatalError("Участников чата видит только аккаунт Telegram: бот видит лишь админов")

    async def message_chain(
        self, chat_id: int | str, message_id: int, depth: int = 0
    ) -> list[dict[str, Any]]:
        """A bot does not read a message by id.

        Raises:
            FatalError: Always.
        """
        raise FatalError("Сообщение по ID читает только аккаунт Telegram: бот так не умеет")

    async def _slot(self, chat_id: int | str) -> None:
        """Wait until the bot and the chat may get one more message.

        Raises:
            RetryableError: No slot in :attr:`MAX_WAIT`.
        """
        bot = f"tg:bot:{self._bot.id}"
        chat = f"{bot}:chat:{chat_id}"
        slots = [(bot, 30, 1), (chat, 1, 1)]
        if (isinstance(chat_id, int) and chat_id < 0) or str(chat_id).startswith("@"):
            slots.append((f"{chat}:minute", 20, 60))  # groups and channels
        for key, limit, window in slots:
            if not await self._limiter.wait_for_slot(key, limit, window, self.MAX_WAIT):
                raise RetryableError("Слишком много сообщений: Telegram ограничивает частоту")

    async def send_message(
        self,
        chat_id: int | str,
        text: str,
        reply_to_message_id: int | None = None,
        buttons: list[tuple[str, str]] | None = None,
        thread_id: int | None = None,
    ) -> int:
        """Send a plain text message; see :meth:`TelegramBotClient.send_message`."""
        await self._slot(chat_id)
        return await self._client.send_message(
            self._bot, chat_id, text, reply_to_message_id, buttons, thread_id
        )

    async def send_photo(
        self,
        chat_id: int | str,
        photo: str | bytes,
        caption: str = "",
        thread_id: int | None = None,
    ) -> int:
        """Send a photo by ``file_id`` or a JPEG; see :meth:`TelegramBotClient.send_photo`."""
        await self._slot(chat_id)
        return await self._client.send_photo(self._bot, chat_id, photo, caption, thread_id)

    async def edit_message_text(self, chat_id: int | str, message_id: int, text: str) -> None:
        """Change a message; see :meth:`TelegramBotClient.edit_message_text`."""
        await self._slot(chat_id)
        await self._client.edit_message_text(self._bot, chat_id, message_id, text)

    async def delete_message(self, chat_id: int | str, message_id: int) -> None:
        """Delete a message; see :meth:`TelegramBotClient.delete_message`."""
        await self._slot(chat_id)
        await self._client.delete_message(self._bot, chat_id, message_id)

    async def set_reaction(self, chat_id: int | str, message_id: int, emoji: str) -> None:
        """Put a reaction; see :meth:`TelegramBotClient.set_reaction`."""
        await self._slot(chat_id)
        await self._client.set_reaction(self._bot, chat_id, message_id, emoji)

    async def copy_message(
        self, chat_id: int | str, from_chat_id: int | str, message_id: int
    ) -> int:
        """Copy a message; see :meth:`TelegramBotClient.copy_message`."""
        await self._slot(chat_id)
        return await self._client.copy_message(self._bot, chat_id, from_chat_id, message_id)

    async def download_file(self, file_id: str) -> bytes:
        """Content of a file; see :meth:`TelegramBotClient.download_file`."""
        return await self._client.download_file(self._bot, file_id)


class BoundTelegramAccount:
    """Account of a credential bound to the client: :class:`TelegramClient` for blocks.

    Sends keep to limits safer for an account of a person than those of bots: 5 messages a
    second per account, 1 a second per chat, 20 a minute per group.
    """

    #: float: Longest wait for a free slot, seconds.
    MAX_WAIT = 15.0

    def __init__(
        self,
        client: TelegramUserClient,
        accounts: TelegramAccounts,
        data: TelegramUserData,
        limiter: RateLimiter,
    ) -> None:
        """Init bound account.

        Args:
            client: Functions of the accounts.
            accounts: Connected accounts of the process.
            data: Session of the credential.
            limiter: Rate limits in Redis.
        """
        self._client = client
        self._accounts = accounts
        self._data = data
        self._limiter = limiter

    #: int: New private dialogs a day: writing first to many strangers gets an account banned.
    NEW_DIALOGS = 20

    async def user_chat(self, username: str) -> int | str:
        """An account finds a person by ``@username`` itself."""
        return "@" + username.lstrip("@")

    async def history(
        self,
        chat_id: int | str,
        since: datetime,
        limit: int,
        until: datetime | None = None,
        thread_id: int = 0,
    ) -> list[dict[str, Any]]:
        """Messages of a chat; see :meth:`TelegramUserClient.history` (10 readings a minute)."""
        if await self._limiter.hit(f"tg:user:{self._data.user_id}:history", 10, 60) is not None:
            raise RetryableError("Слишком часто читается история чатов", 30)
        return await self._client.history(
            await self._connected(), chat_id, since, limit, until, thread_id
        )

    async def ring(self, person: int | str, seconds: int) -> bool:
        """Ring a person; see :meth:`TelegramUserClient.ring`.

        A person — at most once a minute, an account — at most 20 calls an hour: calls to
        strangers too often get an account limited by Telegram.

        Raises:
            FatalError: Too many calls.
        """
        account = f"tg:user:{self._data.user_id}"
        if await self._limiter.hit(f"{account}:ring:{str(person).lower()}", 1, 60) is not None:
            raise FatalError("Этому человеку уже звонили в последнюю минуту")
        if await self._limiter.hit(f"{account}:rings", 20, 3600) is not None:
            raise FatalError("Аккаунт звонил слишком часто: не больше 20 звонков в час")
        return await self._client.ring(await self._connected(), person, seconds)

    async def chat_members(self, chat_id: int | str, limit: int) -> list[dict[str, Any]]:
        """Members of a group; see :meth:`TelegramUserClient.chat_members` (10 a minute)."""
        if await self._limiter.hit(f"tg:user:{self._data.user_id}:members", 10, 60) is not None:
            raise RetryableError("Слишком часто читаются участники чатов", 30)
        return await self._client.chat_members(await self._connected(), chat_id, limit)

    async def message_chain(
        self, chat_id: int | str, message_id: int, depth: int = 0
    ) -> list[dict[str, Any]]:
        """A message and its chain; see :meth:`TelegramUserClient.message_chain` (30 a minute)."""
        if await self._limiter.hit(f"tg:user:{self._data.user_id}:messages", 30, 60) is not None:
            raise RetryableError("Слишком часто читаются сообщения по ID", 30)
        return await self._client.message_chain(await self._connected(), chat_id, message_id, depth)

    async def _dialog(self, chat_id: int | str) -> None:
        """Count a new private dialog of the day; stop after a flood ban of Telegram.

        Raises:
            FatalError: The limit of new dialogs is used up, or Telegram limited the account.
        """
        private = (isinstance(chat_id, int) and chat_id > 0) or (
            isinstance(chat_id, str) and chat_id.startswith("@")
        )
        if not private:
            return
        account = f"tg:user:{self._data.user_id}"
        member = str(chat_id).lower()
        if await self._limiter.known(f"{account}:dialogs", member):
            return
        if await self._limiter.known(f"{account}:flood", "1"):
            raise FatalError(
                "Telegram ограничил аккаунт за сообщения незнакомым людям: новые диалоги "
                "остановлены на сутки"
            )
        today = f"{account}:new:{date.today().isoformat()}"
        if not await self._limiter.add_up_to(today, member, self.NEW_DIALOGS, 2 * 86400):
            raise FatalError(
                f"Лимит новых личных диалогов на сегодня ({self.NEW_DIALOGS}): так Telegram не "
                "заблокирует аккаунт за спам"
            )

    async def _sent(self, chat_id: int | str) -> None:
        """Remember a private dialog: the next messages there are not new."""
        if (isinstance(chat_id, int) and chat_id > 0) or str(chat_id).startswith("@"):
            await self._limiter.remember(
                f"tg:user:{self._data.user_id}:dialogs", str(chat_id).lower()
            )

    async def _flood(self, error: FatalError) -> None:
        """Stop new dialogs for a day when Telegram answers PEER_FLOOD."""
        if "незнакомым" in error.message:
            await self._limiter.remember(f"tg:user:{self._data.user_id}:flood", "1", 86400)

    async def _connected(self) -> Any:
        """Connected Telethon client of the account."""
        return await self._accounts.get(
            self._data.api_id,
            self._data.api_hash.get_secret_value(),
            self._data.session.get_secret_value(),
        )

    async def _slot(self, chat_id: int | str) -> None:
        """Wait until the account and the chat may get one more message.

        Raises:
            RetryableError: No slot in :attr:`MAX_WAIT`.
        """
        account = f"tg:user:{self._data.user_id}"
        chat = f"{account}:chat:{chat_id}"
        slots = [(account, 5, 1), (chat, 1, 1)]
        if (isinstance(chat_id, int) and chat_id < 0) or str(chat_id).startswith("@"):
            slots.append((f"{chat}:minute", 20, 60))  # groups and channels
        for key, limit, window in slots:
            if not await self._limiter.wait_for_slot(key, limit, window, self.MAX_WAIT):
                raise RetryableError("Слишком много сообщений: Telegram ограничивает частоту")

    async def send_message(
        self,
        chat_id: int | str,
        text: str,
        reply_to_message_id: int | None = None,
        buttons: list[tuple[str, str]] | None = None,
        thread_id: int | None = None,
    ) -> int:
        """Send a plain text message; see :meth:`TelegramUserClient.send_message`."""
        if buttons:
            # Before the slot: the error is the same on every retry.
            raise FatalError("Кнопки под сообщением отправляет только бот: выберите бота")
        await self._dialog(chat_id)
        await self._slot(chat_id)
        try:
            sent = await self._client.send_message(
                await self._connected(), chat_id, text, reply_to_message_id, None, thread_id
            )
        except FatalError as error:
            await self._flood(error)
            raise
        await self._sent(chat_id)
        return sent

    async def send_photo(
        self,
        chat_id: int | str,
        photo: str | bytes,
        caption: str = "",
        thread_id: int | None = None,
    ) -> int:
        """Send a photo of the account or a JPEG; see :meth:`TelegramUserClient.send_photo`."""
        await self._dialog(chat_id)
        await self._slot(chat_id)
        try:
            sent = await self._client.send_photo(
                await self._connected(), chat_id, photo, caption, thread_id
            )
        except FatalError as error:
            await self._flood(error)
            raise
        await self._sent(chat_id)
        return sent

    async def edit_message_text(self, chat_id: int | str, message_id: int, text: str) -> None:
        """Change a message; see :meth:`TelegramUserClient.edit_message_text`."""
        await self._slot(chat_id)
        await self._client.edit_message_text(await self._connected(), chat_id, message_id, text)

    async def delete_message(self, chat_id: int | str, message_id: int) -> None:
        """Delete a message; see :meth:`TelegramUserClient.delete_message`."""
        await self._slot(chat_id)
        await self._client.delete_message(await self._connected(), chat_id, message_id)

    async def set_reaction(self, chat_id: int | str, message_id: int, emoji: str) -> None:
        """Put a reaction; see :meth:`TelegramUserClient.set_reaction`."""
        await self._slot(chat_id)
        await self._client.set_reaction(await self._connected(), chat_id, message_id, emoji)

    async def copy_message(
        self, chat_id: int | str, from_chat_id: int | str, message_id: int
    ) -> int:
        """Copy a message; see :meth:`TelegramUserClient.copy_message`."""
        await self._dialog(chat_id)
        await self._slot(chat_id)
        try:
            copied = await self._client.copy_message(
                await self._connected(), chat_id, from_chat_id, message_id
            )
        except FatalError as error:
            await self._flood(error)
            raise
        await self._sent(chat_id)
        return copied

    async def download_file(self, file_id: str) -> bytes:
        """Content of a file; see :meth:`TelegramUserClient.download_file`."""
        return await self._client.download_file(await self._connected(), file_id)


class BoundHttp:
    """HTTP of a run: :class:`HttpClient` for blocks, with the limits of the automation.

    60 requests a minute per automation and 300 per owner; a service limit (``rate``) waits
    for a slot up to :attr:`MAX_WAIT` seconds.
    """

    #: float: Longest wait for a slot of a service, seconds.
    MAX_WAIT = 10.0

    def __init__(
        self, http: SafeHttp, limiter: RateLimiter, automation_id: UUID, owner_id: UUID
    ) -> None:
        """Init.

        Args:
            http: Requests to public addresses.
            limiter: Rate limits in Redis.
            automation_id: The automation of the run.
            owner_id: Its owner.
        """
        self._http = http
        self._limiter = limiter
        self._automation_id = automation_id
        self._owner_id = owner_id

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: list[tuple[str, str]] | None = None,
        headers: dict[str, str] | None = None,
        content: bytes | None = None,
        timeout: float = 15.0,
        allowed_host: str | None = None,
        rate: tuple[str, int] | None = None,
    ) -> HttpReply:
        """Send a request within the limits; see :meth:`SafeHttp.request`."""
        for key, limit in (
            (f"http:a:{self._automation_id}", 60),
            (f"http:o:{self._owner_id}", 300),
        ):
            if await self._limiter.hit(key, limit, 60) is not None:
                raise RetryableError("Слишком много HTTP-запросов: не больше 60 в минуту", 30)
        if rate is not None and not await self._limiter.wait_for_slot(
            f"http:svc:{rate[0]}", rate[1], 1, self.MAX_WAIT
        ):
            raise RetryableError("Сервис ограничивает частоту запросов")
        return await self._http.request(
            method,
            url,
            params=params,
            headers=headers,
            content=content,
            timeout=timeout,
            allowed_host=allowed_host,
        )


class BoundMail:
    """Mailbox of a credential: :class:`MailClient` for blocks, 1 letter a second, 100 a day."""

    #: int: Letters a day per mailbox.
    DAILY = 100

    def __init__(
        self, service: MailService, box: MailBox, limiter: RateLimiter, credential_id: UUID
    ) -> None:
        """Init.

        Args:
            service: SMTP/IMAP functions.
            box: The mailbox.
            limiter: Rate limits in Redis.
            credential_id: The credential (the key of its limits).
        """
        self._service = service
        self._box = box
        self._limiter = limiter
        self._key = f"mail:{credential_id}"

    async def send(self, mail: OutgoingMail) -> str:
        """Send a letter within the limits; see :meth:`MailService.send`."""
        if await self._limiter.hit(f"{self._key}:day", self.DAILY, 86400) is not None:
            raise FatalError(f"Лимит писем на сегодня исчерпан ({self.DAILY} в сутки)")
        if not await self._limiter.wait_for_slot(f"{self._key}:sec", 1, 1, 10.0):
            raise RetryableError("Слишком много писем подряд")
        return await self._service.send(self._box, mail)


class BoundSheets:
    """Google Sheets of a credential bound to the client: :class:`SheetsClient` for blocks."""

    def __init__(self, client: GoogleSheetsClient, key: dict[str, Any]) -> None:
        """Init bound sheets.

        Args:
            client: Google Sheets API.
            key: JSON key of the service account.
        """
        self._client = client
        self._key = key

    async def read_range(self, spreadsheet_id: str, range_: str) -> list[list[str]]:
        """Values of a range; see :meth:`GoogleSheetsClient.read_range`."""
        return await self._client.read_range(self._key, spreadsheet_id, range_)

    async def append_row(self, spreadsheet_id: str, sheet: str, values: list[str]) -> str:
        """Append a row; see :meth:`GoogleSheetsClient.append_row`."""
        return await self._client.append_row(self._key, spreadsheet_id, sheet, values)

    async def update_values(self, spreadsheet_id: str, range_: str, values: list[list[str]]) -> str:
        """Write a range; see :meth:`GoogleSheetsClient.update_values`."""
        return await self._client.update_values(self._key, spreadsheet_id, range_, values)

    async def delete_row(self, spreadsheet_id: str, sheet: str, row_number: int) -> None:
        """Delete a row; see :meth:`GoogleSheetsClient.delete_row`."""
        await self._client.delete_row(self._key, spreadsheet_id, sheet, row_number)


class LimitedAi:
    """AI with the OpenRouter key of the owner: :class:`AiClient` for blocks, daily limit (Р13).

    Every answer is saved to ``ai_usage`` with its cost: the site shows what automations spent.
    """

    def __init__(
        self,
        client: OpenRouterClient,
        quota: AiQuota,
        usage: AiUsageRepository,
        run: "RunContext",
        credential_id: UUID,
        api_key: str,
    ) -> None:
        """Init.

        Args:
            client: OpenRouter.
            quota: Daily counters of AI requests.
            usage: Spending of OpenRouter keys.
            run: Context of the run: owner (the limit is counted for them), automation, node.
            credential_id: OpenRouter credential of the owner.
            api_key: Its key.
        """
        self._client = client
        self._quota = quota
        self._usage = usage
        self._run = run
        self._owner_id = run.owner_id
        self._credential_id = credential_id
        self._api_key = api_key

    async def ask(
        self, model: str, system: str, prompt: str, image: bytes | list[bytes] | None
    ) -> AiReply:
        """Ask a model if the owner has requests left today (photos — one request).

        Raises:
            FatalError: The key is rejected, the limit is used up, the request is rejected.
            RetryableError: The AI is unavailable.
        """
        if not is_model_id(model):
            raise FatalError(f"Неверный id модели: {model}")
        limit = settings.AI.DAILY_LIMIT
        if not await self._quota.take(self._owner_id, limit):
            raise FatalError(f"Лимит ИИ-запросов на сегодня исчерпан ({limit} в сутки)")
        try:
            reply = await self._client.complete(self._api_key, model, system, prompt, image)
        except Exception:
            await self._quota.give_back(self._owner_id)  # no answer — the request is not counted
            raise
        await self._record(reply)
        return reply

    async def _record(self, reply: AiReply) -> None:
        """Save the spending of an answer.

        A failed save is logged, not raised: the answer is paid already, and a retry of the
        step would pay for it again.
        """
        try:
            await self._usage.add(
                AddAiUsageCommand(
                    owner_id=self._owner_id,
                    credential_id=self._credential_id,
                    automation_id=self._run.automation_id,
                    execution_id=self._run.execution_id,
                    node_id=self._run.node_id,
                    model=reply.model,
                    tokens=reply.tokens,
                    cost=reply.cost,
                    is_test=self._run.is_test,
                )
            )
        except DriverError:
            logger.exception(
                "AI spending is not saved.",
                extra={
                    "context": {
                        "execution_id": str(self._run.execution_id),
                        "node_id": self._run.node_id,
                    }
                },
            )


class AutomationValues:
    """Values of one automation: :class:`ValuesStore` for blocks."""

    def __init__(self, repository: ValuesRepository, automation_id: UUID) -> None:
        """Init.

        Args:
            repository: Table of the values.
            automation_id: The automation of the run.
        """
        self._repository = repository
        self._automation_id = automation_id

    async def get(self, key: str) -> str | None:
        """The value, or ``None``."""
        return await self._repository.get(self._automation_id, key)

    async def set(self, key: str, value: str) -> str:
        """Remember the value."""
        return await self._repository.set(self._automation_id, key, value)

    async def add(self, key: str, delta: float) -> str:
        """Add to a number atomically."""
        return await self._repository.add(self._automation_id, key, delta)

    async def get_data(self, key: str) -> Any | None:
        """Data of a key, or ``None``."""
        return await self._repository.get_data(self._automation_id, key)

    async def update_data(
        self, key: str, change: Callable[[Any | None], Any], ttl: timedelta | None
    ) -> Any:
        """Change the data of a key under a lock of its row."""
        expires_at = datetime.now(UTC) + ttl if ttl is not None else None
        return await self._repository.update_data(self._automation_id, key, change, expires_at)

    async def delete(self, key: str) -> bool:
        """Forget a key."""
        return await self._repository.forget(self._automation_id, key)


class RunContext:
    """Context of one run.

    Attributes:
        execution_id: Run.
        automation_id: Automation of the run.
        owner_id: Owner of the automation: credentials are looked up for them only.
        is_test: Test run from the editor.
        trigger_payload: Data of the trigger of the run.
    """

    def __init__(
        self,
        execution: Execution,
        owner_id: UUID,
        secrets: CredentialSecrets,
        bots: TelegramBots,
        telegram_client: TelegramBotClient,
        sheets: GoogleSheetsClient,
        openrouter: OpenRouterClient,
        ai_quota: AiQuota,
        ai_usage: AiUsageRepository,
        limiter: RateLimiter,
        telegram_credentials: list[UUID],
        values: ValuesRepository | None = None,
        accounts: TelegramAccounts | None = None,
        http: SafeHttp | None = None,
        mail: MailService | None = None,
        peers: TelegramPeerRepository | None = None,
        explorers: ExplorerClients | None = None,
        node_states: NodeStateRepository | None = None,
        browser: BrowserClient | None = None,
        shots: ScreenshotStore | None = None,
        starter: RunStarter | None = None,
        automations: AutomationRepository | None = None,
    ) -> None:
        """Init context.

        Args:
            execution: The run.
            owner_id: Owner of the automation.
            secrets: Secrets of the owner's credentials.
            bots: Bots of the process.
            telegram_client: Functions of the bots.
            sheets: Google Sheets API.
            openrouter: OpenRouter.
            ai_quota: Daily limit of AI requests.
            ai_usage: Spending of OpenRouter keys.
            limiter: Rate limits of Telegram sends.
            telegram_credentials: Bots of the schema, the trigger's first.
            values: Values of automations between runs.
            accounts: Connected Telegram accounts of the process (userbots).
            http: Requests to public addresses («HTTP-запрос», CRM).
            mail: SMTP/IMAP functions.
            peers: People the bots saw (a bot writes to @username through them).
            explorers: Clients of the blockchain explorers («Крипто»).
            node_states: States of nodes between runs.
            browser: Scenarios of «Действия на сайте» in the ``browser`` processes.
            shots: Screenshots of runs.
            starter: Starts of the runs of «Запустить для каждого».
            automations: Switched-on automations it may start.
        """
        self.execution_id: UUID = execution.id
        self.automation_id: UUID = execution.automation_id
        self.owner_id: UUID = owner_id
        self.is_test: bool = execution.is_test
        self.trigger_payload: dict[str, Any] = execution.trigger_payload
        self._secrets = secrets
        self._bots = bots
        self._telegram_client = telegram_client
        self._sheets = sheets
        self._openrouter = openrouter
        self._ai_quota = ai_quota
        self._ai_usage = ai_usage
        self._values = values
        self._limiter = limiter
        #: str: Node being executed (set by the engine before a block runs).
        self.node_id: str = ""
        self._telegram_credentials = telegram_credentials
        self._accounts = accounts
        self._http = http
        self._mail = mail
        self._peers = peers
        self._telegram: dict[UUID, TelegramClient] = {}
        self._google: dict[UUID, BoundSheets] = {}
        self._explorers = explorers
        self._node_states = node_states
        self._browser = browser
        self._shots = shots
        self._starter = starter
        self._automations = automations
        #: dict[str, dict]: New states of nodes of this run; the engine saves them at the end.
        self.pending_states: dict[str, dict[str, Any]] = {}

    async def values(self) -> ValuesStore:
        """Values of the automation kept between runs.

        Raises:
            FatalError: Values are not available in this process.
        """
        if self._values is None:
            raise FatalError("Хранилище значений недоступно")
        return AutomationValues(self._values, self.automation_id)

    async def telegram(self, credential_id: UUID) -> TelegramClient:
        """Bot or account of a credential of the automation owner.

        Raises:
            FatalError: No such credential of the owner, it is not Telegram, or its secret
                cannot be read.
        """
        bound = self._telegram.get(credential_id)
        if bound is None:
            secret = await self._secrets.telegram(credential_id, self.owner_id)
            if isinstance(secret, TelegramUserData):
                if self._accounts is None:
                    raise FatalError("Telegram-аккаунты недоступны в этом процессе")
                bound = BoundTelegramAccount(
                    TelegramUserClient(self._accounts), self._accounts, secret, self._limiter
                )
            else:
                bound = BoundTelegramBot(
                    self._telegram_client,
                    self._bots.get(secret),
                    self._limiter,
                    self._peers,
                    credential_id,
                )
            self._telegram[credential_id] = bound
        return bound

    async def download_telegram_file(self, file_id: str) -> bytes:
        """A file received by a bot of the schema: each bot is tried, the trigger's first.

        A ``file_id`` works only with the bot that received the file, so the right bot is
        found without asking the user (usually the automation has one bot).

        Raises:
            FatalError: The schema has no bot, or none of its bots has the file.
            RetryableError: Telegram is unavailable.
        """
        if not self._telegram_credentials:
            raise FatalError("В схеме нет Telegram-бота: фото взять неоткуда")
        error: FatalError | None = None
        for credential_id in self._telegram_credentials:
            try:
                return await (await self.telegram(credential_id)).download_file(file_id)
            except FatalError as failure:
                error = failure
        raise FatalError(
            f"Фото не найдено у ботов этой автоматизации: {error.message if error else ''}"
        )

    async def photo(self, photo: str) -> bytes:
        """A screenshot ``shot:…`` of this run, or a file received by a bot of the schema.

        Raises:
            FatalError: The screenshot is of another run or deleted; no bot has the file.
            RetryableError: Telegram is unavailable.
        """
        photo = photo.strip()
        run = shot_run(photo)
        if run is None:
            return await self.download_telegram_file(photo)
        if run != self.execution_id:
            raise FatalError("Скриншот из другого запуска")
        data = await self._shots.get(photo) if self._shots is not None else None
        if data is None:
            raise FatalError("Скриншот уже удалён: отправьте его до ожидания")
        return data

    async def browser(self) -> BrowserRunner:
        """Browser of «Действия на сайте» for the running node.

        Raises:
            FatalError: The browser is not available in this process.
        """
        if self._browser is None or self._shots is None:
            raise FatalError("Браузер недоступен в этом процессе")
        return BoundBrowser(self._browser, self._shots, self.execution_id, self.node_id)

    async def ai(self, credential_id: UUID) -> AiClient:
        """AI with the OpenRouter key of a credential of the owner, with the daily limit.

        Raises:
            FatalError: No such credential of the owner, it is not OpenRouter, or its secret
                cannot be read.
        """
        api_key = await self._secrets.openrouter_key(credential_id, self.owner_id)
        return LimitedAi(
            self._openrouter, self._ai_quota, self._ai_usage, self, credential_id, api_key
        )

    async def http(self) -> HttpClient:
        """HTTP to public addresses with the limits of the automation.

        Raises:
            FatalError: HTTP is not available in this process.
        """
        if self._http is None:
            raise FatalError("HTTP-запросы недоступны в этом процессе")
        return BoundHttp(self._http, self._limiter, self.automation_id, self.owner_id)

    async def credential(self, credential_id: UUID, type_: str) -> dict[str, Any]:
        """Secret fields of a credential of the owner of the given type.

        Raises:
            FatalError: No such credential of the owner, another type, or unreadable.
        """
        return await self._secrets.data(credential_id, self.owner_id, type_)

    async def email(self, credential_id: UUID) -> MailClient:
        """Mailbox of an email credential of the owner.

        Raises:
            FatalError: No such credential of the owner; mail is not available here.
        """
        if self._mail is None:
            raise FatalError("Почта недоступна в этом процессе")
        data = await self.credential(credential_id, EMAIL_CREDENTIAL)
        return BoundMail(self._mail, MailBox.of(data), self._limiter, credential_id)

    async def google_sheets(self, credential_id: UUID) -> SheetsClient:
        """Google Sheets of a service account credential of the automation owner.

        Raises:
            FatalError: No such credential of the owner, it is not a service account, or its
                secret cannot be read.
        """
        bound = self._google.get(credential_id)
        if bound is None:
            key = await self._secrets.google_key(credential_id, self.owner_id)
            bound = BoundSheets(self._sheets, key)
            self._google[credential_id] = bound
        return bound

    async def explorer(self, network: Network, credential_id: UUID | None) -> ChainExplorer:
        """Explorer of a network with the key of a credential of the owner (Bitcoin — no key).

        Raises:
            FatalError: The explorers are not available in this process, the network needs a
                key and none is chosen, or the credential is not the owner's.
        """
        if self._explorers is None:
            raise FatalError("Обозреватели блокчейнов недоступны")
        return await explorer_of(
            network, credential_id, self.owner_id, self._secrets, self._explorers, self._limiter
        )

    async def load_state(self) -> dict[str, Any] | None:
        """State of the running node: set in this run, or saved by an earlier one."""
        if self.node_id in self.pending_states:
            return self.pending_states[self.node_id]
        if self._node_states is None:
            return None
        return await self._node_states.get(self.automation_id, self.node_id)

    async def keep_image(self, data: bytes) -> str:
        """Keep a picture of this run in the store of screenshots; see ``ExecutionContext``.

        Raises:
            FatalError: No store of screenshots in this process.
        """
        if self._shots is None:
            raise FatalError("Картинки запуска здесь не хранятся")
        return await self._shots.put(self.execution_id, data, settings.BROWSER.SHOT_TTL)

    async def call_automation(self, automation_id: UUID, items: list[Any]) -> list[UUID]:
        """Start a switched-on automation of the owner once per item; see ``ExecutionContext``.

        Raises:
            FatalError: Not available in this process, the automation itself, a too deep chain,
                no such switched-on automation of the owner, or no trigger for calls in it.
        """
        if self._starter is None or self._automations is None:
            raise FatalError("Запуск других автоматизаций недоступен")
        if automation_id == self.automation_id:
            raise FatalError("Автоматизация не может запускать сама себя")
        depth = int(self.trigger_payload.get(CALL_DEPTH) or 0)
        if depth >= MAX_CALL_DEPTH:
            raise FatalError(f"Слишком длинная цепочка запусков: не больше {MAX_CALL_DEPTH}")
        target = await self._automations.get_active(automation_id)
        if target is None or target.owner_id != self.owner_id:
            raise FatalError("Автоматизация не найдена или не включена")
        nodes = target.graph.get("nodes") or []
        trigger = next((n for n in nodes if n.get("type") == CALL_TRIGGER), None)
        if trigger is None:
            raise FatalError("В автоматизации нет триггера «Вызвана из другой автоматизации»")
        started: list[UUID] = []
        for index, item in enumerate(items, 1):
            payload = {
                "item": item,
                "index": index,
                "total": len(items),
                "parent_automation_id": str(self.automation_id),
                "parent_execution_id": str(self.execution_id),
                CALL_DEPTH: depth + 1,
            }
            run_id = await self._starter.start(
                automation_id,
                target.active_version,
                payload,
                # A repeated step (a retry) does not start the item again.
                dedup_key=f"call:{self.execution_id}:{self.node_id}:{index}",
                owner_id=self.owner_id,
                trigger_node_id=str(trigger["id"]),
                limited=False,
            )
            if run_id is not None:
                started.append(run_id)
        return started

    def save_state(self, state: dict[str, Any]) -> None:
        """New state of the running node; the engine saves it (see ``ExecutionContext``)."""
        self.pending_states[self.node_id] = state
