"""Module for load settings form `.env` or if server running with parameter
`dev` from `.env.dev`"""

import urllib.parse
from typing import Self

from dotenv import find_dotenv
from pydantic import AmqpDsn, PostgresDsn, RedisDsn, model_validator
from pydantic.types import PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from allautimize.core.models.core.logger import LoggerLevel

__all__ = ["Settings", "settings"]


class _Settings(BaseSettings):
    """Base settings for all settings.

    Use double underscore for nested env variables.

    Examples:
        `.env` file should look like::

            API__HOST=localhost
            API__LOGGER__LEVEL=DEBUG

            POSTGRES__HOST_EXTERNAL=localhost
            POSTGRES__PORT_EXTERNAL=5432

    Warnings:
        In the case where a value is specified for the same Settings field in multiple
        ways, the selected value is determined as follows
        (in descending order of priority):

        1. Arguments passed to the Settings class initializer.
        2. Environment variables, e.g., my_prefix_special_function as described above.
        3. Variables loaded from a dotenv (.env) file.
        4. Variables loaded from the secrets directory.
        5. The default field values for the Settings model.

    See Also:
        https://docs.pydantic.dev/latest/usage/pydantic_settings/
    """

    def __init__(self, env_file: str = ".env", **kwargs):
        super().__init__(_env_file=find_dotenv(env_file), **kwargs)

    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        arbitrary_types_allowed=True,
        case_sensitive=True,
        env_nested_delimiter="__",
        coerce_numbers_to_str=True,
        extra="ignore",
    )


class Logging(_Settings):
    """Logging settings."""

    #: StrictStr: Level of logging which outs in std
    LEVEL: LoggerLevel = LoggerLevel.DEBUG


class APIServer(_Settings):
    """API settings."""

    # --- API SETTINGS ---
    #: str: API host.
    HOST: str = "localhost"

    # --- SECURITY SETTINGS ---
    #: SecretStr: Secret key for token auth.
    X_API_TOKEN: SecretStr = SecretStr("secret")

    # --- OTHER SETTINGS ---
    #: Logging: Logging settings.
    LOGGER: Logging

    DEBUG_MODE: bool = False

    #: PositiveInt: Largest request body, bytes (schema of 200 nodes fits with a margin).
    MAX_BODY_SIZE: PositiveInt = 1024 * 1024


class Postgresql(_Settings):
    """Postgresql settings."""

    #: str: Postgresql host.
    HOST_EXTERNAL: str = "localhost"
    #: PositiveInt: positive int (x > 0) port of postgresql.
    PORT_EXTERNAL: PositiveInt = 5432
    #: str: Postgresql user.
    USER: str = "postgres"
    #: SecretStr: Postgresql password.
    PASSWORD: SecretStr = SecretStr("postgres")
    #: str: Postgresql database name.
    DATABASE_EXTERNAL: str = "postgres"

    #: PositiveInt: Min count of connections in one pool to postgresql.
    MIN_CONNECTION: PositiveInt = 1
    #: PositiveInt: Max count of connections in one pool  to postgresql.
    MAX_CONNECTION: PositiveInt = 16

    #: str: Concatenation all settings for postgresql in one string. (DSN)
    #  Builds in `build_dsn` after validation.
    DSN: str | None = None

    @model_validator(mode="after")
    def build_dsn(self) -> Self:
        """Build DSN for postgresql.

        Runs after field validation, so defaults are already applied.

        Returns:
            Settings with ``DSN`` filled in.
        """
        self.DSN = str(
            PostgresDsn.build(
                scheme="postgresql",
                username=self.USER,
                password=urllib.parse.quote_plus(self.PASSWORD.get_secret_value()),
                host=self.HOST_EXTERNAL,
                port=self.PORT_EXTERNAL,
                path=self.DATABASE_EXTERNAL,
            ),
        )
        return self


class RabbitMQ(_Settings):
    """RabbitMQ settings."""

    #: str: RabbitMQ host.
    HOST: str = "localhost"
    #: PositiveInt: positive int (x > 0) port of RabbitMQ.
    PORT: PositiveInt = 5672
    #: str: RabbitMQ user.
    USER: str
    #: SecretStr: RabbitMQ password.
    PASSWORD: SecretStr
    #: str: RabbitMQ scheme.
    SCHEMA: str = "amqp"
    #: str: Concatenation all settings for RabbitMQ in one string. (DSN)
    #  Builds in `build_dsn` after validation.
    DSN: str | None = None

    @model_validator(mode="after")
    def build_dsn(self) -> Self:
        """Build DSN for RabbitMQ.

        Runs after field validation, so defaults are already applied.

        Returns:
            Settings with ``DSN`` filled in.
        """
        self.DSN = str(
            AmqpDsn.build(
                scheme=self.SCHEMA,
                username=self.USER,
                password=urllib.parse.quote_plus(self.PASSWORD.get_secret_value()),
                host=self.HOST,
                port=self.PORT,
            ),
        )
        return self


class Redis(_Settings):
    """Redis settings."""

    #: str: Redis host.
    HOST: str = "localhost"

    #: PositiveInt: Redis port.
    PORT: PositiveInt = 6379

    #: SecretStr: Redis password.
    PASSWORD: SecretStr

    #: int: Redis database number.
    DB: int = 0

    #: str: Redis DSN.
    DSN: str | None = None

    @model_validator(mode="after")
    def build_dsn(self) -> Self:
        """Build DSN for redis.

        Runs after field validation, so defaults are already applied.

        Returns:
            Settings with ``DSN`` filled in.
        """
        self.DSN = str(
            RedisDsn.build(
                scheme="redis",
                password=urllib.parse.quote_plus(self.PASSWORD.get_secret_value()),
                host=self.HOST,
                port=self.PORT,
                path=f"/{self.DB}",
            ),
        )
        return self


class Auth(_Settings):
    """Site login settings (stage 3)."""

    #: list[int]: Telegram ids of admins who approve new users. JSON list: ``[1, 2]``.
    ADMIN_TELEGRAM_IDS: list[int] = []
    #: PositiveInt: Lifetime of a login token, seconds.
    LOGIN_TOKEN_TTL: PositiveInt = 300
    #: PositiveInt: Lifetime of a session, seconds (30 days).
    SESSION_TTL: PositiveInt = 30 * 24 * 60 * 60
    #: list[str]: Origins of the site allowed to send POST/PUT/PATCH/DELETE with cookies.
    #: JSON list: ``["https://autoflow.example"]``. Requests without ``Origin`` pass.
    ALLOWED_ORIGINS: list[str] = ["http://localhost:5173"]
    #: bool: ``Secure`` flag of cookies. ``false`` only for http outside localhost.
    COOKIE_SECURE: bool = True


class AuthBot(_Settings):
    """Login bot settings (stage 3). Not the bots of user automations."""

    #: SecretStr: Login bot token from @BotFather.
    TOKEN: SecretStr = SecretStr("")
    #: str: Username of the login bot without ``@``, for the link ``t.me/<username>``.
    USERNAME: str = ""


class Executor(_Settings):
    """Executor settings."""

    #: PositiveInt: How many tasks executor processes at once (RabbitMQ prefetch).
    CONCURRENCY: PositiveInt = 10
    #: PositiveInt: Longest run of an automation, seconds; a longer one fails. 900 — a list of
    #: up to 200 wallets at the rate limits of the blockchain explorers fits.
    RUN_TIMEOUT: PositiveInt = 900
    #: PositiveInt: How far back missed schedule moments are caught up after a pause, seconds.
    SCHEDULE_CATCHUP: PositiveInt = 3600
    #: PositiveInt: How many days finished runs are kept in the history.
    HISTORY_DAYS: PositiveInt = 30
    #: PositiveInt: How many days a failed working run keeps the data of its steps (to look into
    #: the failure); then only the summary stays, as for a successful run.
    FAILED_DATA_DAYS: PositiveInt = 7
    #: PositiveInt: Runs of one user executed at once; more wait in the queue (stage 13).
    USER_MAX_RUNNING: PositiveInt = 5
    #: PositiveInt: Runs one user's triggers may start per minute; more fail (stage 13).
    USER_STARTS_PER_MINUTE: PositiveInt = 60
    #: PositiveInt: Port of the Prometheus metrics of the executor (inside the docker network).
    METRICS_PORT: PositiveInt = 9100


class OpenRouter(_Settings):
    """OpenRouter: the AI of the «Запрос к ИИ» block (stage 12).

    The key is of each user (credential «OpenRouter»), not of the project: the owner's decision
    of 2026-10-22, see docs/development-plan.md (Р12).
    """

    #: str: Base URL of the OpenAI-compatible API.
    BASE_URL: str = "https://openrouter.ai/api/v1"
    #: str: Model of a new block. Users may choose any model of OpenRouter.
    DEFAULT_MODEL: str = "openai/gpt-4o-mini"
    #: PositiveInt: Timeout of one request, seconds.
    TIMEOUT: PositiveInt = 60
    #: PositiveInt: Longest answer, tokens.
    MAX_TOKENS: PositiveInt = 1024
    #: PositiveInt: How long spending of a key (GET /key, /credits) is cached, seconds.
    KEY_CACHE_TTL: PositiveInt = 180
    #: PositiveInt: How long the catalog of models (GET /models) is cached, seconds.
    MODELS_CACHE_TTL: PositiveInt = 3600


class Explorers(_Settings):
    """Blockchain explorers of the «Крипто» blocks (stage 20). Keys are of the users (Р20)."""

    #: str: Tronscan API (TRON).
    TRONSCAN_URL: str = "https://apilist.tronscanapi.com/api"
    #: str: TronGrid (TRON): only the view call of the USDT blacklist, without a key.
    TRONGRID_URL: str = "https://api.trongrid.io"
    #: str: Etherscan API v2 (Ethereum).
    ETHERSCAN_URL: str = "https://api.etherscan.io/v2/api"
    #: str: blockchain.info (Bitcoin), without a key.
    BLOCKCHAIN_INFO_URL: str = "https://blockchain.info"
    #: str: mempool.space (Bitcoin): the reserve when blockchain.info refuses.
    MEMPOOL_URL: str = "https://mempool.space/api"
    #: str: TonAPI v2 (TON), with a key of the user or at its public limit (TZ-controls, этап 7).
    TONAPI_URL: str = "https://tonapi.io/v2"
    #: str: CoinGecko API: rates of coins to USD («Курс криптовалюты»), without a key.
    COINGECKO_URL: str = "https://api.coingecko.com/api/v3"
    #: str: Pages of addresses of Oklink: the mark «Sanction» («Санкции по кошельку»).
    OKLINK_URL: str = "https://www.oklink.com/ru"
    #: PositiveInt: Timeout of one request, seconds.
    TIMEOUT: PositiveInt = 20
    #: PositiveInt: Requests a second per Tronscan key (shared by all executor instances).
    TRONSCAN_PER_SECOND: PositiveInt = 4
    #: PositiveInt: Requests a second per Etherscan key.
    ETHERSCAN_PER_SECOND: PositiveInt = 4
    #: PositiveInt: Requests a second to the Bitcoin explorers from the whole service (no keys).
    BITCOIN_PER_SECOND: PositiveInt = 1
    #: PositiveInt: Requests a second per TonAPI key, and without a key — from the whole service.
    TONAPI_PER_SECOND: PositiveInt = 1
    #: PositiveInt: Pages of transfers read for one address and period at most.
    MAX_PAGES: PositiveInt = 10


class Browser(_Settings):
    """The ``browser`` process: Chromium for «Действия на сайте»."""

    #: PositiveInt: Scenarios one ``browser`` process runs at once (RabbitMQ prefetch).
    MAX_PAGES: PositiveInt = 2
    #: PositiveInt: How long a step waits for its caption or field to appear, seconds.
    STEP_TIMEOUT: PositiveInt = 10
    #: PositiveInt: How long an address loads at most, seconds.
    PAGE_TIMEOUT: PositiveInt = 30
    #: PositiveInt: Longest scenario, seconds; a longer one fails.
    RUN_TIMEOUT: PositiveInt = 240
    #: PositiveInt: Life of a screenshot in Redis if a run never finished, seconds. A finished
    #: run deletes its screenshots at once.
    SHOT_TTL: PositiveInt = 3600
    #: PositiveInt: Port of the checking proxy of Chromium inside the ``browser`` container.
    PROXY_PORT: PositiveInt = 8899
    #: list[str]: Host names opened even in the internal network. Only for the acceptance stand
    #: (its mock site); empty in production.
    ALLOWED_PRIVATE_HOSTS: list[str] = []


class AILimits(_Settings):
    """Limits of the AI blocks."""

    #: PositiveInt: AI requests of one user per day (Р13): a safety cap against a runaway
    #: automation spending the user's OpenRouter balance.
    DAILY_LIMIT: PositiveInt = 200


class Settings(_Settings):
    """Server settings.

    Formed from `.env` or `.env.dev` if server running with parameter
    `dev`.
    """

    #: APIServer: API settings. Contains all settings for API.
    API: APIServer

    #: Postgresql: Postgresql settings.
    POSTGRES: Postgresql

    #: RabbitMQ: RabbitMQ settings.
    RABBITMQ: RabbitMQ

    #: Redis: Redis settings.
    REDIS: Redis

    #: Auth: Site login settings. Optional until stage 3.
    AUTH: Auth = Auth.model_construct()

    #: AuthBot: Login bot settings. Optional until stage 3.
    AUTH_BOT: AuthBot = AuthBot.model_construct()

    #: Executor: Executor settings.
    EXECUTOR: Executor = Executor.model_construct()

    #: Explorers: Blockchain explorers of the «Крипто» blocks.
    EXPLORERS: Explorers = Explorers.model_construct()

    #: Browser: Chromium of «Действия на сайте».
    BROWSER: Browser = Browser.model_construct()

    #: OpenRouter: AI of the «Запрос к ИИ» block (stage 12).
    OPENROUTER: OpenRouter = OpenRouter.model_construct()

    #: AILimits: Limits of the AI blocks.
    AI: AILimits = AILimits.model_construct()

    #: SecretStr: Fernet key for encrypting credentials, the same for the API and the executor.
    #: Without it the credentials endpoints answer 500 (``infrastructure/crypto.py``).
    CREDENTIALS_KEY: SecretStr = SecretStr("")


settings: Settings = Settings()  # noqa
