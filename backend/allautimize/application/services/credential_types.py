"""Types of credentials: their secret fields and the form on the site.

A new type: a model of its secret fields, an entry in :func:`default_credential_types` and
a check in ``clients/credential_checks.py``.
"""

import builtins
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from cryptography.hazmat.primitives import serialization
from pydantic import Field, SecretStr, field_validator, model_validator

from allautimize.application.blocks.ai.ask import OPENROUTER_CREDENTIAL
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
from allautimize.application.blocks.google_sheets.base import GOOGLE_SERVICE_ACCOUNT_CREDENTIAL
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_BOT_CREDENTIAL,
    TELEGRAM_CREDENTIAL,
    TELEGRAM_USER_CREDENTIAL,
)
from allautimize.core.models.base import BaseModel

__all__ = [
    "GOOGLE_SERVICE_ACCOUNT_CREDENTIAL",
    "OPENROUTER_CREDENTIAL",
    "OpenRouterData",
    "TelegramBotData",
    "TelegramUserData",
    "GoogleServiceAccountData",
    "ApiKeyData",
    "EmailData",
    "Bitrix24Data",
    "NotionData",
    "AmoCrmData",
    "MetrikaData",
    "EMAIL_PRESETS",
    "CredentialTypeSpec",
    "CredentialTypeRegistry",
    "default_credential_types",
]

#: re.Pattern: API key of OpenRouter.
_OPENROUTER_KEY = re.compile(r"^sk-or-[A-Za-z0-9_-]{20,}$")
#: re.Pattern: Token from @BotFather: ``<bot id>:<secret>``.
_BOT_TOKEN = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")


class TelegramBotData(BaseModel):
    """Secret of ``telegram_bot``."""

    token: SecretStr = Field(title="Токен бота")

    @field_validator("token")
    @classmethod
    def _token_format(cls, value: SecretStr) -> SecretStr:
        """The token looks like ``123456789:AA…``."""
        if not _BOT_TOKEN.match(value.get_secret_value()):
            raise ValueError("Неверный формат токена: ожидается 123456789:AA… от @BotFather")
        return value


class TelegramUserData(BaseModel):
    """Secret of ``telegram_user``: a session of a Telegram account (userbot).

    Made by the login by code (``services/telegram_login.py``), never typed by hand: the
    session gives full access to the account.
    """

    api_id: int = Field(title="api_id", gt=0)
    api_hash: SecretStr = Field(title="api_hash")
    session: SecretStr = Field(title="Сессия")
    #: int: Telegram id of the account: one account is connected once (as a bot, Р2).
    user_id: int = Field(title="ID аккаунта", gt=0)


class GoogleServiceAccountData(BaseModel):
    """Secret of ``google_service_account``."""

    key_json: SecretStr = Field(title="JSON-ключ")

    @field_validator("key_json")
    @classmethod
    def _key_format(cls, value: SecretStr) -> SecretStr:
        """A JSON key of a service account with a readable private key."""
        try:
            key = json.loads(value.get_secret_value())
        except json.JSONDecodeError as error:
            raise ValueError("Ключ должен быть JSON-файлом сервисного аккаунта") from error
        if not isinstance(key, dict) or key.get("type") != "service_account":
            raise ValueError("Это не ключ сервисного аккаунта (type ≠ service_account)")
        if not key.get("client_email") or not key.get("private_key"):
            raise ValueError("В ключе нет client_email или private_key")
        try:
            serialization.load_pem_private_key(str(key["private_key"]).encode(), password=None)
        except (ValueError, TypeError) as error:
            raise ValueError("Закрытый ключ (private_key) повреждён") from error
        return value

    def key(self) -> dict[str, Any]:
        """Parsed JSON key."""
        parsed: dict[str, Any] = json.loads(self.key_json.get_secret_value())
        return parsed


#: re.Pattern: A domain name: letters, digits, dashes, dots, at least one dot.
_DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
#: re.Pattern: Incoming webhook of Bitrix24: ``https://<portal>/rest/<user>/<code>/``.
#: re.Pattern: API key of a blockchain explorer: letters, digits, dashes, no spaces.
_EXPLORER_KEY = re.compile(r"^[A-Za-z0-9-]{16,100}$")
#: re.Pattern: A key of TonAPI: letters, digits and ``_-.=``.
_TONAPI_KEY = re.compile(r"^[A-Za-z0-9_.=-]{16,300}$")
_BITRIX_HOOK = re.compile(r"^https://([a-z0-9.-]+)/rest/(\d+)/([a-z0-9]+)/?$")
#: re.Pattern: Account of amoCRM or Kommo: a subdomain or its address.
_AMO_ACCOUNT = re.compile(r"^(?:https?://)?([a-z0-9-]+)\.(amocrm\.ru|amocrm\.com|kommo\.com)/?$")


def _domain(value: str) -> str:
    """A bare domain from a domain or an address.

    Raises:
        ValueError: Not a domain.
    """
    value = value.strip().lower()
    value = re.sub(r"^https?://", "", value).split("/")[0].split(":")[0]
    if not _DOMAIN.match(value):
        raise ValueError("Укажите домен сервиса, например api.example.com")
    return value


class ApiKeyData(BaseModel):
    """Secret of ``api_key``: a key of any HTTP API and where it goes."""

    auth: Literal["bearer", "header", "query", "basic"] = Field(
        default="bearer", title="Как передавать ключ"
    )
    name: str = Field(
        default="",
        title="Имя заголовка или параметра",
        description="Для «свой заголовок» и «параметр в адресе», например X-API-Key или api_key",
        max_length=100,
    )
    username: str = Field(default="", title="Логин (для Basic)", max_length=200)
    secret: SecretStr = Field(title="Ключ или пароль")
    allowed_domain: str = Field(
        title="Разрешённый домен",
        description="Ключ уйдёт только на этот домен и его поддомены, например api.example.com",
    )
    check_url: str = Field(
        default="",
        title="Адрес для проверки (необязательно)",
        description="GET-запрос с ключом при сохранении; ждём ответ 2xx",
    )

    @field_validator("allowed_domain")
    @classmethod
    def _allowed(cls, value: str) -> str:
        return _domain(value)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = value.strip()
        if value and not re.match(r"^[A-Za-z0-9_.-]+$", value):
            raise ValueError("Имя — латиница, цифры, точка, дефис и подчёркивание")
        return value

    @field_validator("check_url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        value = value.strip()
        if value and not value.startswith(("http://", "https://")):
            raise ValueError("Адрес начинается с http:// или https://")
        return value


#: dict[str, dict[str, Any]]: Mail services: servers and ports.
EMAIL_PRESETS: dict[str, dict[str, Any]] = {
    "yandex": {"smtp_host": "smtp.yandex.ru", "smtp_port": 465, "imap_host": "imap.yandex.ru"},
    "mailru": {"smtp_host": "smtp.mail.ru", "smtp_port": 465, "imap_host": "imap.mail.ru"},
    "gmail": {"smtp_host": "smtp.gmail.com", "smtp_port": 465, "imap_host": "imap.gmail.com"},
}


class EmailData(BaseModel):
    """Secret of ``email``: a mailbox with an app password."""

    provider: Literal["yandex", "mailru", "gmail", "custom"] = Field(
        default="yandex", title="Почтовый сервис"
    )
    address: str = Field(title="Адрес почты", max_length=254)
    password: SecretStr = Field(title="Пароль приложения")
    sender_name: str = Field(default="", title="Имя отправителя", max_length=100)
    smtp_host: str = Field(default="", title="Сервер отправки (SMTP)")
    smtp_port: int = Field(default=465, title="Порт SMTP", ge=1, le=65535)
    imap_host: str = Field(default="", title="Сервер входящих (IMAP)")
    imap_port: int = Field(default=993, title="Порт IMAP", ge=1, le=65535)

    @field_validator("address")
    @classmethod
    def _address(cls, value: str) -> str:
        value = value.strip()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value):
            raise ValueError("Неверный адрес почты")
        return value

    @model_validator(mode="after")
    def _servers(self) -> "EmailData":
        """Servers of a known service are filled by the service."""
        preset = EMAIL_PRESETS.get(self.provider)
        if preset is not None:
            self.smtp_host = preset["smtp_host"]
            self.smtp_port = preset["smtp_port"]
            self.imap_host = preset["imap_host"]
            self.imap_port = 993
        elif not self.smtp_host.strip() or not self.imap_host.strip():
            raise ValueError("Для своего сервера укажите адреса SMTP и IMAP")
        return self


class TonApiKeyData(BaseModel):
    """Secret of ``tonapi``: a key of tonconsole.com (longer than keys of other explorers)."""

    api_key: SecretStr = Field(title="API-ключ")

    @field_validator("api_key")
    @classmethod
    def _key_format(cls, value: SecretStr) -> SecretStr:
        """A key is one word without spaces."""
        key = value.get_secret_value().strip()
        if not _TONAPI_KEY.match(key):
            raise ValueError("Неверный формат ключа: скопируйте его целиком, без пробелов")
        return SecretStr(key)


class ExplorerKeyData(BaseModel):
    """Secret of ``tronscan`` and ``etherscan``: an API key of the user."""

    api_key: SecretStr = Field(title="API-ключ")

    @field_validator("api_key")
    @classmethod
    def _key_format(cls, value: SecretStr) -> SecretStr:
        """A key is one word of letters, digits and dashes."""
        key = value.get_secret_value().strip()
        if not _EXPLORER_KEY.match(key):
            raise ValueError("Неверный формат ключа: скопируйте его целиком, без пробелов")
        return SecretStr(key)


class Bitrix24Data(BaseModel):
    """Secret of ``bitrix24``: the address of an incoming webhook."""

    webhook_url: SecretStr = Field(
        title="Адрес входящего вебхука",
        description="https://ваш-портал.bitrix24.ru/rest/1/abc123…/",
    )

    @field_validator("webhook_url")
    @classmethod
    def _hook(cls, value: SecretStr) -> SecretStr:
        url = value.get_secret_value().strip()
        url = re.sub(r"/[a-z.]+\.json$", "/", url)  # pasted together with a method name
        if not _BITRIX_HOOK.match(url):
            raise ValueError("Ожидается адрес вида https://портал.bitrix24.ru/rest/1/код/")
        return SecretStr(url.rstrip("/") + "/")

    def base(self) -> str:
        """Address the methods are added to."""
        return self.webhook_url.get_secret_value()

    def portal(self) -> str:
        """Domain of the portal (not secret)."""
        found = _BITRIX_HOOK.match(self.base())
        return found.group(1) if found else ""


class NotionData(BaseModel):
    """Secret of ``notion``: the token of an internal integration."""

    token: SecretStr = Field(title="Токен интеграции", description="ntn_… или secret_…")

    @field_validator("token")
    @classmethod
    def _token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value().strip()
        if not re.match(r"^(ntn_|secret_)[A-Za-z0-9]{20,}$", token):
            raise ValueError("Токен Notion начинается с ntn_ или secret_")
        return SecretStr(token)


class AmoCrmData(BaseModel):
    """Secret of ``amocrm``: the account and a long-lived token of a private integration."""

    account: str = Field(title="Адрес аккаунта", description="https://ваша-компания.amocrm.ru")
    token: SecretStr = Field(title="Долгосрочный токен")

    @field_validator("account")
    @classmethod
    def _account(cls, value: str) -> str:
        value = value.strip().lower()
        found = _AMO_ACCOUNT.match(value)
        if found is None and re.match(r"^[a-z0-9-]+$", value):
            return f"https://{value}.amocrm.ru"
        if found is None:
            raise ValueError("Ожидается адрес вида https://компания.amocrm.ru")
        return f"https://{found.group(1)}.{found.group(2)}"

    @field_validator("token")
    @classmethod
    def _token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value().strip()
        if len(token) < 100 or " " in token:
            raise ValueError("Вставьте долгосрочный токен целиком")
        return SecretStr(token)


class JiraData(BaseModel):
    """Secret of ``jira``: the address of Jira and a token; the email — only for Jira Cloud."""

    url: str = Field(
        title="Адрес Jira",
        description="https://jira.компания.ru или https://компания.atlassian.net",
    )
    token: SecretStr = Field(
        title="Токен", description="Data Center: Personal Access Token; Cloud: API token"
    )
    email: str = Field(
        default="", title="Email (только для Jira Cloud)", description="Пусто — Jira Data Center"
    )

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            value = f"https://{value}"
        if not re.match(r"^https?://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?$", value):
            raise ValueError("Ожидается адрес вида https://jira.компания.ru")
        return value.removesuffix("/browse")

    @field_validator("token")
    @classmethod
    def _token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value().strip()
        if len(token) < 16 or " " in token:
            raise ValueError("Вставьте токен целиком, без пробелов")
        return SecretStr(token)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip()
        if value and "@" not in value:
            raise ValueError("Ожидается email аккаунта Atlassian")
        return value


class MetrikaData(BaseModel):
    """Secret of ``yandex_metrika``: an OAuth token and the counter."""

    token: SecretStr = Field(title="OAuth-токен")
    counter_id: int = Field(title="Номер счётчика", gt=0)


class OpenRouterData(BaseModel):
    """Secret of ``openrouter``: an API key of the user (each account brings its own)."""

    api_key: SecretStr = Field(title="API-ключ OpenRouter")

    @field_validator("api_key")
    @classmethod
    def _key_format(cls, value: SecretStr) -> SecretStr:
        """A key looks like ``sk-or-…`` without spaces."""
        key = value.get_secret_value().strip()
        if not _OPENROUTER_KEY.match(key):
            raise ValueError("Неверный формат ключа: ожидается sk-or-… из openrouter.ai → Keys")
        return SecretStr(key)


@dataclass(frozen=True)
class CredentialTypeSpec:
    """Type of credentials.

    Attributes:
        type: Stable id, the value of ``credential_type`` of blocks.
        title: Name on the site.
        description: Hint for the user.
        data_model: Model of the secret fields.
        login: Made by a login by code, not by the form of its fields.
    """

    type: str
    title: str
    description: str
    data_model: builtins.type[BaseModel]
    login: bool = False

    def data_schema(self) -> dict[str, Any]:
        """JSON Schema of the form of the secret fields (``writeOnly``)."""
        schema = self.data_model.model_json_schema()
        schema.pop("title", None)
        schema.pop("description", None)
        return schema


class CredentialTypeRegistry:
    """Known types of credentials."""

    def __init__(self, specs: Iterable[CredentialTypeSpec]) -> None:
        """Init registry.

        Args:
            specs: Types of credentials.
        """
        self._specs = {spec.type: spec for spec in specs}

    def get(self, type_: str) -> CredentialTypeSpec | None:
        """Type by id, or ``None`` if it is unknown."""
        return self._specs.get(type_)

    def all(self) -> list[CredentialTypeSpec]:
        """All types."""
        return list(self._specs.values())

    def title_of(self, type_: str) -> str:
        """Name of a type for errors, also of the type that accepts a bot or an account."""
        if type_ == TELEGRAM_CREDENTIAL:
            return "Telegram-бот или аккаунт"
        spec = self._specs.get(type_)
        return spec.title if spec else type_


def default_credential_types() -> CredentialTypeRegistry:
    """Registry with all types of the project."""
    return CredentialTypeRegistry(
        [
            CredentialTypeSpec(
                type=TELEGRAM_BOT_CREDENTIAL,
                title="Telegram-бот",
                description=(
                    "Токен бота от @BotFather. Чтобы бот видел все сообщения в группе, отключите "
                    "privacy mode: @BotFather → /setprivacy → Disable. Для реакций на сообщения "
                    "бот должен быть администратором группы. Один бот — одна программа: если его "
                    "уже опрашивает другая программа или включён webhook, триггер не сработает."
                ),
                data_model=TelegramBotData,
            ),
            CredentialTypeSpec(
                type=TELEGRAM_USER_CREDENTIAL,
                title="Telegram-аккаунт",
                description=(
                    "Ваш аккаунт Telegram (юзербот): пишет от вашего имени и видит все ваши "
                    "чаты, без добавления бота. Вход по номеру и коду из Telegram; api_id и "
                    "api_hash — на my.telegram.org → API development tools. За спам и массовые "
                    "рассылки Telegram блокирует сам аккаунт. Кнопок под сообщениями и реакций "
                    "как триггера у аккаунта нет — для них нужен бот."
                ),
                data_model=TelegramUserData,
                login=True,
            ),
            CredentialTypeSpec(
                type=GOOGLE_SERVICE_ACCOUNT_CREDENTIAL,
                title="Google (сервисный аккаунт)",
                description=(
                    "JSON-ключ сервисного аккаунта: Google Cloud Console → включите Google Sheets "
                    "API → IAM → Service Accounts → Keys → Add key → JSON. Затем откройте таблице "
                    "доступ «Редактор» для client_email из ключа (…@….iam.gserviceaccount.com)."
                ),
                data_model=GoogleServiceAccountData,
            ),
            CredentialTypeSpec(
                type=OPENROUTER_CREDENTIAL,
                title="OpenRouter (ИИ)",
                description=(
                    "Ваш API-ключ для блока «Запрос к ИИ»: openrouter.ai → Keys → Create key, "
                    "пополните баланс (Credits). Запросы оплачиваются с вашего счёта OpenRouter; "
                    "у ключа можно задать лимит расходов."
                ),
                data_model=OpenRouterData,
            ),
            CredentialTypeSpec(
                type=API_KEY_CREDENTIAL,
                title="API-ключ",
                description=(
                    "Ключ любого сервиса для блока «HTTP-запрос». Укажите, как его передавать "
                    "(Bearer, свой заголовок, параметр, логин и пароль), и домен, на который он "
                    "может уходить: на другой адрес ключ не отправится."
                ),
                data_model=ApiKeyData,
            ),
            CredentialTypeSpec(
                type=EMAIL_CREDENTIAL,
                title="Почта",
                description=(
                    "Ящик на Яндексе, Mail.ru, Gmail или своём сервере: отправка писем и триггер "
                    "«Новое письмо». Нужен пароль приложения (не обычный пароль) и включённый IMAP."
                ),
                data_model=EmailData,
            ),
            CredentialTypeSpec(
                type=BITRIX24_CREDENTIAL,
                title="Bitrix24",
                description=(
                    "Входящий вебхук портала: «Разработчикам → Другое → Входящий вебхук», права "
                    "CRM, Задачи и Пользователи. Скопируйте адрес вебхука целиком."
                ),
                data_model=Bitrix24Data,
            ),
            CredentialTypeSpec(
                type=NOTION_CREDENTIAL,
                title="Notion",
                description=(
                    "Токен внутренней интеграции: notion.so/profile/integrations → "
                    "New integration. "
                    "Затем откройте базу → «…» → Connections → добавьте интеграцию."
                ),
                data_model=NotionData,
            ),
            CredentialTypeSpec(
                type=JIRA_CREDENTIAL,
                title="Jira",
                description=(
                    "Jira Data Center: профиль → Personal Access Tokens → Create token. "
                    "Jira Cloud: id.atlassian.com → Security → API tokens, и email аккаунта. "
                    "Блоки видят то же, что владелец токена."
                ),
                data_model=JiraData,
            ),
            CredentialTypeSpec(
                type=AMOCRM_CREDENTIAL,
                title="amoCRM",
                description=(
                    "Адрес аккаунта и долгосрочный токен: amoCRM → amoМаркет → «⋯» → Создать "
                    "интеграцию → Внешняя → вкладка «Ключи и доступы» → Долгосрочный токен."
                ),
                data_model=AmoCrmData,
            ),
            CredentialTypeSpec(
                type=METRIKA_CREDENTIAL,
                title="Яндекс.Метрика",
                description=(
                    "OAuth-токен с правом «Изменение статистики и параметров счётчиков» "
                    "(oauth.yandex.ru) и номер счётчика — для офлайн-конверсий."
                ),
                data_model=MetrikaData,
            ),
            CredentialTypeSpec(
                type=TRONSCAN_CREDENTIAL,
                title="Tronscan (TRON)",
                description=(
                    "API-ключ для блоков «Крипто» с адресами TRON: tronscan.org → войдите → "
                    "профиль → API Keys → Create. Бесплатного ключа хватает на проверки "
                    "сотен кошельков в час."
                ),
                data_model=ExplorerKeyData,
            ),
            CredentialTypeSpec(
                type=ETHERSCAN_CREDENTIAL,
                title="Etherscan (Ethereum)",
                description=(
                    "API-ключ для блоков «Крипто» с адресами Ethereum: etherscan.io → войдите → "
                    "API Dashboard → Add. Адресам Bitcoin ключ не нужен."
                ),
                data_model=ExplorerKeyData,
            ),
            CredentialTypeSpec(
                type=TONAPI_CREDENTIAL,
                title="TonAPI (TON)",
                description=(
                    "Ключ для блоков «Крипто» с адресами TON: tonconsole.com → войдите через "
                    "Telegram → TonAPI → API keys → Create. Без ключа адреса TON тоже проверяются, "
                    "но медленнее — общий лимит на весь сервис."
                ),
                data_model=TonApiKeyData,
            ),
        ]
    )
