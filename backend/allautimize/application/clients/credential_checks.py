"""Live checks of credentials: the external service accepts the secret.

Secrets are never logged: the bot token is passed to aiogram (it does not log URLs);
for Google see ``google_auth.py``.
"""

from typing import Any

import httpx
from aiogram import Bot
from aiogram.utils.token import TokenValidationError

from allautimize.application.blocks.amocrm import api as amocrm
from allautimize.application.blocks.base import FatalError, RetryableError
from allautimize.application.blocks.bitrix24 import api as bitrix24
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
)
from allautimize.application.blocks.http.request import apply_key
from allautimize.application.blocks.jira import api as jira
from allautimize.application.blocks.metrika import api as metrika
from allautimize.application.blocks.notion import api as notion
from allautimize.application.clients.bot import TelegramBotClient
from allautimize.application.clients.google_auth import GoogleTokens
from allautimize.application.clients.mail import MailBox, MailClient
from allautimize.application.clients.safe_http import SafeHttp
from allautimize.application.clients.telegram_user import AccountMe, TelegramLogin
from allautimize.application.models.app.crypto import USDT_TON
from allautimize.core.settings import settings

__all__ = [
    "CredentialChecker",
    "CHECK_TIMEOUT",
    "telegram_bot_message",
    "telegram_user_message",
    "openrouter_message",
]

#: float: Timeout of one check request, seconds.
CHECK_TIMEOUT = 10.0


def telegram_bot_message(details: dict[str, Any]) -> str:
    """Text of a successful check of a bot: «Подключено: @bot»."""
    return f"Подключено: @{details['username']}"


def telegram_user_message(details: dict[str, Any]) -> str:
    """Text of a successful check of an account: «Подключено: @name» or the name."""
    if details.get("username"):
        return f"Подключено: @{details['username']}"
    return f"Подключено: {details.get('first_name') or 'аккаунт Telegram'}"


def account_details(me: AccountMe) -> dict[str, Any]:
    """Details of an account for the site (the phone without the middle digits)."""
    return {
        "user_id": me.user_id,
        "username": me.username,
        "first_name": me.first_name,
        "phone": me.phone,
    }


def openrouter_message(details: dict[str, Any]) -> str:
    """Text of a successful check of an OpenRouter key, with the rest of its limit if any."""
    remaining = details.get("limit_remaining")
    if isinstance(remaining, (int, float)):
        return f"Подключено: осталось ${remaining:.2f} из лимита ключа"
    return "Подключено: ключ OpenRouter принят"


class CredentialChecker:
    """Asks the external service whether it accepts a secret."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        telegram: TelegramBotClient,
        login: TelegramLogin | None = None,
        safe: SafeHttp | None = None,
        mail: MailClient | None = None,
    ) -> None:
        """Init checker.

        Args:
            http: HTTP client of the process (Google).
            telegram: Calls to Telegram with errors already mapped to block errors.
            login: Short connections of Telegram accounts (their checks).
            safe: Requests to addresses users type (API keys, CRM).
            mail: SMTP/IMAP of mailboxes.
        """
        self._http = http
        self._telegram = telegram
        self._login = login or TelegramLogin()
        self._safe = safe or SafeHttp()
        self._mail = mail or MailClient()

    async def integration_info(
        self, type_: str, data: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        """Check a credential of a service and tell what the service says about it.

        Args:
            type_: Type of the credential.
            data: Its secret fields, revealed.

        Returns:
            Text for the user and the details (no secret).

        Raises:
            FatalError: The service rejects the secret.
            RetryableError: The service is unavailable.
        """
        if type_ == API_KEY_CREDENTIAL:
            return await self._api_key_info(data)
        if type_ == EMAIL_CREDENTIAL:
            return await self._email_info(data)
        if type_ == BITRIX24_CREDENTIAL:
            details = await bitrix24.whoami(self._safe, data)
            return f"Подключено: {details['portal']}", details
        if type_ == NOTION_CREDENTIAL:
            details = await notion.whoami(self._safe, data)
            where = details.get("workspace") or details.get("name") or "Notion"
            return f"Подключено: {where}", details
        if type_ == JIRA_CREDENTIAL:
            details = await jira.whoami(self._safe, data)
            return f"Подключено: {details['name'] or details['url']}", details
        if type_ == AMOCRM_CREDENTIAL:
            details = await amocrm.whoami(self._safe, data)
            return f"Подключено: {details.get('name') or details['account']}", details
        if type_ in (TRONSCAN_CREDENTIAL, TONAPI_CREDENTIAL, ETHERSCAN_CREDENTIAL):
            return await self._explorer_info(type_, str(data["api_key"])), {}
        if type_ == METRIKA_CREDENTIAL:
            details = await metrika.whoami(self._safe, data)
            return f"Подключено: счётчик «{details.get('name') or data['counter_id']}»", details
        raise FatalError("Проверка этого типа подключения не поддерживается")

    async def _explorer_info(self, type_: str, api_key: str) -> str:
        """Check a key of a blockchain explorer (Tronscan, TonAPI, Etherscan)."""
        if type_ == TRONSCAN_CREDENTIAL:
            return await self._tronscan_info(api_key)
        if type_ == TONAPI_CREDENTIAL:
            return await self._tonapi_info(api_key)
        return await self._etherscan_info(api_key)

    async def _tronscan_info(self, api_key: str) -> str:
        """A request of Tronscan that needs a key (the wallet of the USDT contract).

        Raises:
            FatalError: Tronscan does not accept the key.
            RetryableError: Tronscan is unavailable.
        """
        url = f"{settings.EXPLORERS.TRONSCAN_URL.rstrip('/')}/account/wallet"
        params = {"address": "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"}
        response = await self._explorer_get(url, "Tronscan", params, {"TRON-PRO-API-KEY": api_key})
        if response.status_code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            raise FatalError("Tronscan не принял ключ: проверьте его в tronscan.org → API Keys")
        if not response.is_success:
            raise RetryableError("Tronscan недоступен")
        return "Подключено: ключ Tronscan принят"

    async def _tonapi_info(self, api_key: str) -> str:
        """The account of the USDT jetton master in TonAPI with the key.

        Raises:
            FatalError: TonAPI does not accept the key.
            RetryableError: TonAPI is unavailable.
        """
        url = f"{settings.EXPLORERS.TONAPI_URL.rstrip('/')}/accounts/{USDT_TON}"
        response = await self._explorer_get(
            url, "TonAPI", {}, {"Authorization": f"Bearer {api_key}"}
        )
        if response.status_code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            raise FatalError("TonAPI не принял ключ: проверьте его в tonconsole.com → API keys")
        if not response.is_success:
            raise RetryableError("TonAPI недоступен")
        return "Подключено: ключ TonAPI принят"

    async def _etherscan_info(self, api_key: str) -> str:
        """``balance`` of an address in Etherscan API v2: the key and its limit are fine.

        Raises:
            FatalError: Etherscan does not accept the key.
            RetryableError: Etherscan is unavailable or the limit of the key is used up.
        """
        params = {
            "chainid": "1",
            "module": "account",
            "action": "balance",
            "address": "0xdAC17F958D2ee523a2206206994597C13D831ec7",
            "tag": "latest",
            "apikey": api_key,
        }
        response = await self._explorer_get(
            settings.EXPLORERS.ETHERSCAN_URL, "Etherscan", params, {}
        )
        if not response.is_success:
            raise RetryableError("Etherscan недоступен")
        body = response.json() if response.content else {}
        if str(body.get("status")) == "1":
            return "Подключено: ключ Etherscan принят"
        if "rate limit" in str(body.get("result", "")).lower():
            raise RetryableError("Etherscan: превышен лимит запросов ключа, повторите позже")
        raise FatalError("Etherscan не принял ключ: проверьте его в etherscan.io → API Dashboard")

    async def _explorer_get(
        self, url: str, name: str, params: dict[str, str], headers: dict[str, str]
    ) -> httpx.Response:
        """GET of an explorer for a check; the key is in ``params``/``headers`` and not logged.

        The addresses of the explorers are fixed in the settings, not typed by users: the plain
        client is used, not the SSRF-safe one.

        Raises:
            RetryableError: The service is unavailable.
        """
        try:
            return await self._http.get(url, params=params, headers=headers, timeout=CHECK_TIMEOUT)
        except httpx.HTTPError as error:
            raise RetryableError(f"{name} недоступен") from error

    async def _api_key_info(self, data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """An API key: a GET to its check address, if there is one."""
        domain = str(data["allowed_domain"])
        details: dict[str, Any] = {"allowed_domain": domain, "auth": data.get("auth")}
        url = str(data.get("check_url") or "")
        if not url:
            return f"Ключ сохранён: уходит только на {domain}", details
        headers: dict[str, str] = {}
        params: list[tuple[str, str]] = []
        apply_key(data, headers, params)
        reply = await self._safe.request(
            "GET", url, params=params, headers=headers, timeout=CHECK_TIMEOUT, allowed_host=domain
        )
        if not 200 <= reply.status < 300:
            raise FatalError(f"Сервис не принял ключ: ответ {reply.status}")
        return f"Подключено: {domain} ответил {reply.status}", details

    async def _email_info(self, data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """A mailbox: login to SMTP (must work) and IMAP (told apart)."""
        result = await self._mail.check(MailBox.of(data))
        details = {"address": data["address"], **result}
        if result["smtp"] != "ok":
            raise FatalError(f"Отправка: {result['smtp']}")
        if result["imap"] != "ok":
            return f"Отправка работает. Входящие: {result['imap']}", details
        return f"Подключено: {data['address']}, отправка и входящие работают", details

    async def options(
        self, type_: str, data: dict[str, Any], kind: str, parent: str
    ) -> list[dict[str, str]]:
        """A list of the service for a field of a block (pipelines, stages, databases, goals).

        Raises:
            FatalError: The service rejects the secret, or the list is unknown.
            RetryableError: The service is unavailable.
        """
        if type_ == EMAIL_CREDENTIAL and kind == "email.folders":
            return [{"value": f, "label": f} for f in await self._mail.folders(MailBox.of(data))]
        # The kind of a list names its service: «bitrix24.stages» needs a Bitrix24 credential.
        services = {
            "bitrix24": (BITRIX24_CREDENTIAL, bitrix24.options),
            "notion": (NOTION_CREDENTIAL, notion.options),
            "amocrm": (AMOCRM_CREDENTIAL, amocrm.options),
            "metrika": (METRIKA_CREDENTIAL, metrika.options),
            "jira": (JIRA_CREDENTIAL, jira.options),
        }
        service = services.get(kind.split(".")[0])
        if service is None or service[0] != type_:
            raise FatalError(f"Неизвестный список: {kind}")
        return await service[1](self._safe, data, kind, parent)

    async def telegram_user_details(
        self, api_id: int, api_hash: str, session: str
    ) -> dict[str, Any]:
        """Who a saved account is: the session still works.

        Returns:
            ``user_id``, ``username``, ``first_name``, ``phone`` (masked).

        Raises:
            FatalError: The session is ended or the account is banned.
            RetryableError: Telegram is unavailable.
        """
        return account_details(await self._login.me(api_id, api_hash, session))

    async def log_out_telegram_user(self, api_id: int, api_hash: str, session: str) -> None:
        """End the session of a deleted account credential in Telegram (errors are ignored)."""
        await self._login.log_out(api_id, api_hash, session)

    async def check_telegram_bot(self, token: str) -> str:
        """``getMe`` of the bot.

        Returns:
            Text for the user: «Подключено: @bot».

        Raises:
            FatalError: Telegram does not accept the token.
            RetryableError: Telegram is unavailable.
        """
        return telegram_bot_message(await self.telegram_bot_details(token))

    async def telegram_bot_details(self, token: str) -> dict[str, Any]:
        """``getMe`` of the bot: name and rights in groups.

        Returns:
            ``username``, ``first_name``, ``can_join_groups``, ``can_read_all_group_messages``.

        Raises:
            FatalError: Telegram does not accept the token.
            RetryableError: Telegram is unavailable.
        """
        try:
            bot = Bot(token)
        except TokenValidationError as error:
            raise FatalError("Неверный формат токена бота") from error
        # Бот на один вызов: непроверенный токен не попадает в общий TelegramBots.
        try:
            me = await self._telegram.get_me_info(bot)
        finally:
            await bot.session.close()
        return {
            "username": me.username,
            "first_name": me.first_name,
            "can_join_groups": bool(me.can_join_groups),
            "can_read_all_group_messages": bool(me.can_read_all_group_messages),
        }

    async def check_google_service_account(self, key: dict[str, Any]) -> str:
        """Get an access token for the service account (JWT bearer grant).

        Args:
            key: Parsed JSON key of the service account.

        Returns:
            Text for the user: «Подключено: <client_email>».

        Raises:
            FatalError: Google does not accept the key.
            RetryableError: Google is unavailable.
        """
        # Not the cached tokens of the process: the key is not saved yet.
        await GoogleTokens(self._http, CHECK_TIMEOUT).request(key)
        return f"Подключено: {key['client_email']}"

    async def check_openrouter(self, api_key: str) -> str:
        """``GET /key`` of OpenRouter: the key is accepted; its spending limit if it has one.

        Returns:
            Text for the user: «Подключено: …».

        Raises:
            FatalError: OpenRouter does not accept the key.
            RetryableError: OpenRouter is unavailable.
        """
        return openrouter_message(await self.openrouter_details(api_key))

    async def openrouter_details(self, api_key: str) -> dict[str, Any]:
        """``GET /key`` of OpenRouter: limit and spending of the key, USD.

        Returns:
            ``limit``, ``limit_remaining`` (``None`` — no limit), ``usage_monthly``.

        Raises:
            FatalError: OpenRouter does not accept the key.
            RetryableError: OpenRouter is unavailable.
        """
        try:
            response = await self._http.get(
                f"{settings.OPENROUTER.BASE_URL.rstrip('/')}/key",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=CHECK_TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise RetryableError("OpenRouter недоступен") from error
        if response.status_code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            raise FatalError("OpenRouter не принял ключ: проверьте его в openrouter.ai → Keys")
        if not response.is_success:
            raise RetryableError("OpenRouter недоступен")
        data = (response.json() or {}).get("data") or {}
        return {
            "limit": data.get("limit"),
            "limit_remaining": data.get("limit_remaining"),
            "usage_monthly": data.get("usage_monthly"),
        }
