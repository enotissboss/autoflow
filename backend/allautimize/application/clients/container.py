"""All clients in declarative container."""

from collections.abc import AsyncIterable

import httpx
from dishka import Provider, Scope, provide

from allautimize.application.clients.blockchain_info import BlockchainInfoClient
from allautimize.application.clients.bot import TelegramBotClient, TelegramBots
from allautimize.application.clients.credential_checks import CHECK_TIMEOUT, CredentialChecker
from allautimize.application.clients.etherscan import EtherscanClient
from allautimize.application.clients.explorer_http import ExplorerHttp
from allautimize.application.clients.google_auth import GoogleTokens
from allautimize.application.clients.google_sheets import SHEETS_TIMEOUT, GoogleSheetsClient
from allautimize.application.clients.login_bot import LoginBotAvatars, LoginBotNotifier
from allautimize.application.clients.mail import MailClient
from allautimize.application.clients.openrouter import OpenRouterClient
from allautimize.application.clients.safe_http import SafeHttp
from allautimize.application.clients.telegram_user import (
    TelegramAccounts,
    TelegramLogin,
    TelegramUserClient,
)
from allautimize.application.clients.tonapi import TonApiClient
from allautimize.application.clients.tronscan import TronscanClient
from allautimize.core.settings import settings


class ExplorersHttp(httpx.AsyncClient):
    """HTTP client of the blockchain explorers (its own type for DI)."""


class ClientsProvider(Provider):
    """Provider for Clients."""

    telegram_bot_client = provide(TelegramBotClient, scope=Scope.APP)
    telegram_user_client = provide(TelegramUserClient, scope=Scope.APP)
    telegram_login = provide(TelegramLogin, scope=Scope.APP)
    mail_client = provide(MailClient, scope=Scope.APP)

    @provide(scope=Scope.APP)
    async def get_safe_http(self) -> AsyncIterable[SafeHttp]:
        """Requests to addresses from users (SSRF-safe); closed with the container."""
        http = SafeHttp()
        try:
            yield http
        finally:
            await http.close()

    @provide(scope=Scope.APP)
    async def get_telegram_accounts(self) -> AsyncIterable[TelegramAccounts]:
        """Telegram accounts (userbots) of the process; disconnected with the container."""
        accounts = TelegramAccounts()
        try:
            yield accounts
        finally:
            await accounts.close()

    @provide(scope=Scope.APP)
    async def get_telegram_bots(self) -> AsyncIterable[TelegramBots]:
        """Bots of user credentials; their HTTP sessions are closed with the container."""
        bots = TelegramBots()
        try:
            yield bots
        finally:
            await bots.close()

    @provide(scope=Scope.APP)
    async def get_login_bot_notifier(self) -> AsyncIterable[LoginBotNotifier]:
        """Login bot client for notifications; closed with the container."""
        notifier = LoginBotNotifier(
            LoginBotNotifier.create_bot(settings.AUTH_BOT.TOKEN.get_secret_value())
        )
        try:
            yield notifier
        finally:
            await notifier.close()

    @provide(scope=Scope.APP)
    async def get_login_bot_avatars(self) -> AsyncIterable[LoginBotAvatars]:
        """Login bot client for profile photos; closed with the container."""
        avatars = LoginBotAvatars(
            LoginBotNotifier.create_bot(settings.AUTH_BOT.TOKEN.get_secret_value())
        )
        try:
            yield avatars
        finally:
            await avatars.close()

    @provide(scope=Scope.APP)
    async def get_credential_checker(
        self, telegram: TelegramBotClient, login: TelegramLogin, safe: SafeHttp, mail: MailClient
    ) -> AsyncIterable[CredentialChecker]:
        """Live checks of credentials with their own HTTP client; closed with the container."""
        async with httpx.AsyncClient(timeout=CHECK_TIMEOUT) as http:
            yield CredentialChecker(http, telegram, login, safe, mail)

    @provide(scope=Scope.APP)
    async def get_google_sheets_client(self) -> AsyncIterable[GoogleSheetsClient]:
        """Google Sheets with its own HTTP client and token cache; closed with the container."""
        async with httpx.AsyncClient(timeout=SHEETS_TIMEOUT) as http:
            yield GoogleSheetsClient(http, GoogleTokens(http, SHEETS_TIMEOUT))

    @provide(scope=Scope.APP)
    async def get_openrouter_client(self) -> AsyncIterable[OpenRouterClient]:
        """OpenRouter with its own HTTP client; closed with the container."""
        async with httpx.AsyncClient(timeout=settings.OPENROUTER.TIMEOUT) as http:
            yield OpenRouterClient(http)

    @provide(scope=Scope.APP)
    async def get_explorers_http(self) -> AsyncIterable[ExplorersHttp]:
        """HTTP client of the blockchain explorers; closed with the container."""
        async with ExplorersHttp(timeout=settings.EXPLORERS.TIMEOUT) as http:
            yield http

    @provide(scope=Scope.APP)
    def get_tronscan_client(self, http: ExplorersHttp) -> TronscanClient:
        """Tronscan (TRON) and the TronGrid view call."""
        return TronscanClient(ExplorerHttp(http, "Tronscan"), ExplorerHttp(http, "TronGrid"))

    @provide(scope=Scope.APP)
    def get_tonapi_client(self, http: ExplorersHttp) -> TonApiClient:
        """TonAPI (TON)."""
        return TonApiClient(ExplorerHttp(http, "TonAPI"))

    @provide(scope=Scope.APP)
    def get_etherscan_client(self, http: ExplorersHttp) -> EtherscanClient:
        """Etherscan API v2 (Ethereum)."""
        return EtherscanClient(ExplorerHttp(http, "Etherscan"))

    @provide(scope=Scope.APP)
    def get_blockchain_info_client(self, http: ExplorersHttp) -> BlockchainInfoClient:
        """blockchain.info and mempool.space (Bitcoin)."""
        return BlockchainInfoClient(
            ExplorerHttp(http, "blockchain.info"), ExplorerHttp(http, "mempool.space")
        )
