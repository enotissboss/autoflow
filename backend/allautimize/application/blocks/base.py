"""Base of the blocks: the block interface, its errors and the execution context protocol.

A block is a universal building piece of a schema (CLAUDE.md §8). It knows nothing about
dishka, repositories or clients: everything it needs comes through :class:`ExecutionContext`,
which the executor implements (stage 7).
"""

import builtins
import copy
import functools
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any, ClassVar, Generic, Literal, Protocol, TypeVar, cast
from uuid import UUID

from pydantic import BaseModel as PydanticBaseModel
from pydantic import ConfigDict, Field, ValidationError

from allautimize.application.blocks.history import summarize
from allautimize.application.models.app.browser import BrowserOutcome, BrowserStep
from allautimize.application.models.app.crypto import AssetSpec, Network, Transfer, TxInfo
from allautimize.application.models.app.graph import DEFAULT_PORT
from allautimize.core.models.base import BaseModel

__all__ = [
    "BlockCategory",
    "TriggerKind",
    "Port",
    "PortOptions",
    "ValuesStore",
    "STOP_PORT",
    "RetryPolicy",
    "BlockResult",
    "TriggerEvent",
    "BlockError",
    "RetryableError",
    "FatalError",
    "TelegramClient",
    "SheetsClient",
    "AiReply",
    "AiClient",
    "ExecutionContext",
    "HttpReply",
    "HttpClient",
    "OutgoingMail",
    "MailClient",
    "BlockSettings",
    "BlockOutput",
    "Block",
    "TriggerBlock",
    "credential_field",
    "optional_credential_field",
    "template_field",
    "choice_field",
    "ScheduleTriggerBlock",
    "WaitFor",
    "WaitBlock",
    "MAX_WAIT",
    "TIMEOUT_PORT",
    "CREDENTIAL_WIDGET",
    "validation_message",
]

#: str: ``x-widget`` of a settings field with the id of a user credential.
CREDENTIAL_WIDGET = "credential"
#: timedelta: Longest wait of a waiting block (Р8).
MAX_WAIT = timedelta(days=7)
#: str: Port of a waiting block when the time is out.
TIMEOUT_PORT = "timeout"


class BlockCategory(StrEnum):
    """Category of a block in the palette."""

    TRIGGER = "trigger"
    CONDITION = "condition"
    ACTION = "action"
    TRANSFORM = "transform"


class TriggerKind(StrEnum):
    """Source of events of a trigger block."""

    TELEGRAM_MESSAGE = "telegram_message"
    TELEGRAM_REACTION = "telegram_reaction"
    SCHEDULE = "schedule"
    #: A pause: no event, only the deadline («Пауза»).
    TIMER = "timer"
    #: A button under a message of the bot was pressed (callback_query).
    TELEGRAM_CALLBACK = "telegram_callback"
    #: A new letter in a mailbox (IMAP).
    EMAIL = "email"
    #: A check of a source by a timer («Ждать перевод»): no event, the block asks the source.
    POLL = "poll"
    #: Started by another automation («Запустить для каждого», TZ-aurora, этап 8).
    CALL = "call"


#: str: Port of a block that ends the whole run successfully («Завершить»): the steps left are
#: skipped, even in other branches.
STOP_PORT = "__stop__"


@dataclass(frozen=True)
class PortOptions:
    """Outputs taken from a list in the settings of a node («Развилка», «ИИ разложит», кнопки).

    Attributes:
        setting: Name of the list setting; its items are the titles of the outputs.
        prefix: Ids of the outputs are ``<prefix><1-based index>``, so renaming keeps the links.
        extra: Outputs after the list («Другое», «Время вышло»).
        limit: Most items that become outputs.
    """

    setting: str
    prefix: str
    extra: tuple["Port", ...] = ()
    limit: int = 10


@dataclass(frozen=True)
class Port:
    """Output of a block: ``id`` is the value of ``edge.source_port``."""

    id: str
    title: str


@dataclass(frozen=True)
class RetryPolicy:
    """Retries of a block call after :class:`RetryableError`.

    Attributes:
        max_attempts: Attempts including the first one.
        backoff: Pause before each retry, seconds.
    """

    max_attempts: int = 3
    backoff: tuple[float, ...] = (1, 5, 15)


OutputT = TypeVar("OutputT", bound="BlockOutput")
SettingsT = TypeVar("SettingsT", bound="BlockSettings")


@dataclass(frozen=True)
class BlockResult(Generic[OutputT]):
    """Result of a block: its data and the port to go on through."""

    output: OutputT
    port: str = DEFAULT_PORT


@dataclass(frozen=True)
class TriggerEvent:
    """Event from a trigger source (Telegram update, schedule tick).

    Attributes:
        kind: Source of the event.
        payload: Raw data of the event; its shape is defined by the source.
    """

    kind: TriggerKind
    payload: dict[str, Any] = field(default_factory=dict)


class BlockError(Exception):
    """Error of a block. ``message`` is a text for the user."""

    def __init__(self, message: str) -> None:
        """Init error.

        Args:
            message: Text for the user: it goes to the step and the run.
        """
        super().__init__(message)
        self.message = message


class RetryableError(BlockError):
    """Temporary error: network, 5xx, 429. The call may be repeated."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        """Init error.

        Args:
            message: Text for the user.
            retry_after: In how many seconds to repeat (429), if the service said so.
        """
        super().__init__(message)
        self.retry_after = retry_after


class FatalError(BlockError):
    """Permanent error: 4xx, wrong data. Repeating does not help."""


class TelegramClient(Protocol):
    """Telegram bot of a user credential, as blocks see it."""

    async def send_message(
        self,
        chat_id: int | str,
        text: str,
        reply_to_message_id: int | None = None,
        buttons: list[tuple[str, str]] | None = None,
        thread_id: int | None = None,
    ) -> int:
        """Send a plain text message; ``buttons`` — (text, callback data) under the message,
        ``thread_id`` — a topic of a supergroup.

        Returns:
            Id of the sent message.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: Telegram rejected the request (no chat, bot blocked…).
        """
        ...

    async def send_photo(
        self,
        chat_id: int | str,
        photo: str | bytes,
        caption: str = "",
        thread_id: int | None = None,
    ) -> int:
        """Send a photo by its ``file_id``, or a JPEG file (a screenshot of a run).

        Returns:
            Id of the sent message.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: Telegram rejected the request (no chat, wrong file_id…).
        """
        ...

    async def edit_message_text(self, chat_id: int | str, message_id: int, text: str) -> None:
        """Change the text of a message of the bot.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: No such message of the bot.
        """
        ...

    async def delete_message(self, chat_id: int | str, message_id: int) -> None:
        """Delete a message.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: No such message or no right to delete it.
        """
        ...

    async def set_reaction(self, chat_id: int | str, message_id: int, emoji: str) -> None:
        """Put a reaction of the bot on a message; empty — remove it.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: Telegram rejected the reaction.
        """
        ...

    async def copy_message(
        self, chat_id: int | str, from_chat_id: int | str, message_id: int
    ) -> int:
        """Copy a message to another chat; returns the id of the new message.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: No such message or chat.
        """
        ...

    async def download_file(self, file_id: str) -> bytes:
        """Content of a file the bot received (up to 20 MB).

        Raises:
            RetryableError: Telegram is unavailable.
            FatalError: No such file of this bot, or it is too big.
        """
        ...

    async def user_chat(self, username: str) -> int | str:
        """Private chat with a person by ``@username`` (a bot finds them among people it saw).

        Raises:
            FatalError: A bot does not know such a person.
        """
        ...

    async def history(
        self,
        chat_id: int | str,
        since: datetime,
        limit: int,
        until: datetime | None = None,
        thread_id: int = 0,
    ) -> list[dict[str, Any]]:
        """Messages of a chat newer than ``since``, newest first (Bot API shape).

        Only an account reads history: a bot sees only new messages.

        Args:
            chat_id: Id, ``@username`` or exact title of the chat.
            since: Oldest moment (inclusive).
            limit: Most messages.
            until: Newest moment (exclusive); ``None`` — now.
            thread_id: Only a topic of a forum or the thread of a channel post (0 — all).

        Raises:
            FatalError: A bot, or no such chat.
            RetryableError: Telegram is unavailable.
        """
        ...

    async def ring(self, person: int | str, seconds: int) -> bool:
        """Ring a person and hang up, no conversation (TZ-aurora, этап 13); whether they picked up.

        Only an account calls.

        Raises:
            FatalError: A bot, no such person, calls forbidden, too many calls.
            RetryableError: Telegram is unavailable.
        """
        ...

    async def chat_members(self, chat_id: int | str, limit: int) -> list[dict[str, Any]]:
        """Members of a group (Bot API ``User`` each, ``is_bot`` too), at most ``limit``.

        Only an account lists members: a bot sees only the administrators.

        Raises:
            FatalError: A bot, no such chat, or the members of the group are hidden.
            RetryableError: Telegram is unavailable.
        """
        ...

    async def message_chain(
        self, chat_id: int | str, message_id: int, depth: int = 0
    ) -> list[dict[str, Any]]:
        """A message by id and the messages it answers, up to ``depth`` of them (Bot API shape).

        Only an account reads a message by id. Empty — no such message.

        Raises:
            FatalError: A bot, or no such chat.
            RetryableError: Telegram is unavailable.
        """
        ...


@dataclass(frozen=True)
class AiReply:
    """Answer of an AI model.

    Attributes:
        text: Text of the answer.
        model: Model that answered.
        tokens: Tokens of the request and the answer.
        cost: Cost of the answer, dollars; ``None`` — OpenRouter did not say.
    """

    text: str
    model: str
    tokens: int
    cost: float | None = None


class AiClient(Protocol):
    """AI (OpenRouter key of the user), as blocks see it. Limited per user and day (Р13)."""

    async def ask(
        self, model: str, system: str, prompt: str, image: bytes | list[bytes] | None
    ) -> AiReply:
        """Ask a model; ``image`` is a photo (JPEG, PNG, WebP) or several to look at.

        Raises:
            RetryableError: The AI is unavailable or asks to wait.
            FatalError: The key is rejected, the daily limit is used up, the request is rejected.
        """
        ...


class SheetsClient(Protocol):
    """Google Sheets of a service account credential, as blocks see it."""

    async def read_range(self, spreadsheet_id: str, range_: str) -> list[list[str]]:
        """Values of an A1 range (as shown in the sheet), rows of cells.

        Raises:
            RetryableError: Google is unavailable or asks to wait.
            FatalError: No access, no spreadsheet, wrong range.
        """
        ...

    async def update_values(self, spreadsheet_id: str, range_: str, values: list[list[str]]) -> str:
        """Write values into an A1 range; returns the updated range.

        Raises:
            RetryableError: Google is unavailable or asks to wait.
            FatalError: No access, no such spreadsheet or range.
        """
        ...

    async def delete_row(self, spreadsheet_id: str, sheet: str, row_number: int) -> None:
        """Delete a row of a sheet (1 — the first row).

        Raises:
            RetryableError: Google is unavailable or asks to wait.
            FatalError: No access, no such spreadsheet or sheet.
        """
        ...

    async def append_row(self, spreadsheet_id: str, sheet: str, values: list[str]) -> str:
        """Append a row after the table of a sheet.

        Returns:
            A1 range of the appended row.

        Raises:
            RetryableError: Google is unavailable or asks to wait.
            FatalError: No access, no spreadsheet or sheet.
        """
        ...


class ValuesStore(Protocol):
    """Values of an automation between runs: texts, numbers are texts too."""

    async def get(self, key: str) -> str | None:
        """The value, or ``None`` if nothing was remembered."""
        ...

    async def set(self, key: str, value: str) -> str:
        """Remember the value; returns it."""
        ...

    async def add(self, key: str, delta: float) -> str:
        """Add to a number atomically; returns the new value.

        Raises:
            FatalError: The remembered value is not a number.
        """
        ...

    async def get_data(self, key: str) -> Any | None:
        """Data of a key (a list, a record); ``None`` — nothing, or its time is out."""
        ...

    async def update_data(
        self, key: str, change: Callable[[Any | None], Any], ttl: timedelta | None
    ) -> Any:
        """Change the data of a key atomically (old → new); returns the new data.

        Args:
            key: Name of the key.
            change: Old data (``None`` — nothing) → new data; may raise :class:`FatalError`.
            ttl: How long the key is kept after the change (``None`` — forever).
        """
        ...

    async def delete(self, key: str) -> bool:
        """Forget a key; whether it was there."""
        ...


@dataclass(frozen=True)
class HttpReply:
    """Answer of a service to an HTTP request.

    Attributes:
        status: HTTP status.
        headers: Headers, names in lower case (``set-cookie`` left out).
        content: Body (cut at the size limit).
        truncated: The body was longer and is cut.
        url: Address of the answer, after redirects.
    """

    status: int
    headers: dict[str, str] = field(default_factory=dict)
    content: bytes = b""
    truncated: bool = False
    url: str = ""

    @property
    def text(self) -> str:
        """Body as text (UTF-8, wrong bytes replaced)."""
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        """Body as JSON.

        Raises:
            ValueError: Not JSON.
        """
        import json

        return json.loads(self.content or b"null")


class HttpClient(Protocol):
    """HTTP to public addresses only, with the limits of the automation (SSRF-safe)."""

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
        """Send a request.

        Args:
            rate: (key, requests a second) of the service, e.g. ``("amocrm:<account>", 7)``.

        Raises:
            FatalError: Address not allowed (internal network, port), too big a body.
            RetryableError: No answer in time, the connection broke, over the limit.
        """
        ...


@dataclass(frozen=True)
class OutgoingMail:
    """A letter to send.

    Attributes:
        to: Addresses.
        subject: Subject.
        text: Text (plain, or HTML when ``html``).
        html: The text is HTML.
        cc: Copy.
        bcc: Hidden copy.
        reply_to: Reply-To address.
        in_reply_to: ``Message-ID`` of the letter answered (the same thread).
        attachments: (file name, content type, bytes).
    """

    to: list[str]
    subject: str
    text: str
    html: bool = False
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    reply_to: str = ""
    in_reply_to: str = ""
    attachments: list[tuple[str, str, bytes]] = field(default_factory=list)


class MailClient(Protocol):
    """Mailbox of a credential, as blocks see it."""

    async def send(self, mail: OutgoingMail) -> str:
        """Send a letter; returns its ``Message-ID``.

        Raises:
            FatalError: Wrong password, the address does not exist, the letter is rejected.
            RetryableError: The mail server is unavailable, over the limit.
        """
        ...


class ChainExplorer(Protocol):
    """Explorer of one blockchain with the key of a credential, as blocks see it («Крипто»)."""

    async def balance(self, address: str, asset: AssetSpec) -> Decimal:
        """Balance of an asset of the address, in units of the asset.

        Raises:
            RetryableError: The explorer is unavailable or asks to wait.
            FatalError: The key is rejected, the request is wrong.
        """
        ...

    async def transfers(self, address: str, asset: AssetSpec, since: datetime) -> list[Transfer]:
        """Transfers of an asset to and from the address since a moment, newest first.

        Raises:
            RetryableError: The explorer is unavailable or asks to wait.
            FatalError: The key is rejected; too many transfers for the period.
        """
        ...

    async def transaction(self, tx_hash: str) -> TxInfo | None:
        """Transaction by hash, ``None`` — not found.

        Raises:
            RetryableError: The explorer is unavailable or asks to wait.
            FatalError: The key is rejected.
        """
        ...

    async def multisig_signers(self, address: str) -> int:
        """Keys of the Owner Permission of a TRON wallet.

        Raises:
            FatalError: Not TRON; the key is rejected.
            RetryableError: The explorer is unavailable.
        """
        ...

    async def usdt_blacklisted(self, address: str) -> bool:
        """Whether USDT of the address are frozen by Tether (TRON, Ethereum).

        Raises:
            FatalError: Bitcoin; the key is rejected.
            RetryableError: The explorer is unavailable.
        """
        ...


class BrowserRunner(Protocol):
    """Clean browser of «Действия на сайте»: a scenario of steps from start to end."""

    async def run(self, steps: list[BrowserStep], error_screenshot: bool) -> BrowserOutcome:
        """Run the steps on a page; a failed step is in the outcome, not an exception.

        Args:
            steps: Steps with the templates put in.
            error_screenshot: Take a screenshot when a step fails.

        Returns:
            What the page showed; screenshots are references of this run.

        Raises:
            RetryableError: The browser is unavailable (no answer in time).
        """
        ...


class ExecutionContext(Protocol):
    """What a block may use during a run. Implemented by the executor (stage 7).

    Attributes:
        execution_id: Run.
        automation_id: Automation of the run.
        owner_id: Owner of the automation: credentials are looked up for them only.
        is_test: Test run from the editor.
        trigger_payload: Data of the trigger of the run.
    """

    execution_id: UUID
    automation_id: UUID
    owner_id: UUID
    is_test: bool
    trigger_payload: dict[str, Any]

    async def values(self) -> "ValuesStore":
        """Values of the automation kept between runs («Запомнить / Взять значение»)."""
        ...

    async def telegram(self, credential_id: UUID) -> TelegramClient:
        """Telegram client of a credential of the automation owner.

        Raises:
            FatalError: No such credential for the owner.
        """
        ...

    async def download_telegram_file(self, file_id: str) -> bytes:
        """A file received by a Telegram bot of this automation (its trigger or a wait).

        Raises:
            FatalError: The automation has no bot, or none of its bots has the file.
            RetryableError: Telegram is unavailable.
        """
        ...

    async def photo(self, photo: str) -> bytes:
        """A photo for a block: a screenshot ``shot:…`` of this run, or a file of a bot.

        Raises:
            FatalError: The screenshot is deleted or of another run; no bot has the file.
            RetryableError: Telegram is unavailable.
        """
        ...

    async def browser(self) -> BrowserRunner:
        """Browser of «Действия на сайте».

        Raises:
            FatalError: The browser is not available in this process.
        """
        ...

    async def ai(self, credential_id: UUID) -> AiClient:
        """AI with the OpenRouter key of a credential of the owner, with the daily limit.

        Raises:
            FatalError: No such credential for the owner.
        """
        ...

    async def google_sheets(self, credential_id: UUID) -> SheetsClient:
        """Google Sheets of a service account credential of the automation owner.

        Raises:
            FatalError: No such credential for the owner.
        """
        ...

    async def http(self) -> HttpClient:
        """HTTP to public addresses with the limits of the automation."""
        ...

    async def credential(self, credential_id: UUID, type_: str) -> dict[str, Any]:
        """Secret fields of a credential of the owner of the given type (keys, tokens).

        Raises:
            FatalError: No such credential of the owner, another type, or unreadable.
        """
        ...

    async def email(self, credential_id: UUID) -> MailClient:
        """Mailbox of an email credential of the owner.

        Raises:
            FatalError: No such credential of the owner.
        """
        ...

    async def explorer(self, network: Network, credential_id: UUID | None) -> ChainExplorer:
        """Explorer of a network with the key of a credential of the owner (Bitcoin — no key).

        Raises:
            FatalError: The network needs a key and there is none, or it is not the owner's.
        """
        ...

    async def load_state(self) -> dict[str, Any] | None:
        """State of the running node saved by an earlier run; ``None`` — never saved."""
        ...

    async def keep_image(self, data: bytes) -> str:
        """Keep a picture of this run (a page of a PDF, a frame of a video) for «ИИ: данные с фото».

        Returns:
            Reference ``shot:…`` that the photo fields take; it lives while the run goes on.

        Raises:
            FatalError: Pictures are not kept in this process.
        """
        ...

    async def call_automation(self, automation_id: UUID, items: list[Any]) -> list[UUID]:
        """Start a switched-on automation of the owner once per item (TZ-aurora, этап 8).

        The automation must have the trigger «Вызвана из другой автоматизации»; its runs wait in
        the queue of the owner like any others. A repeated step does not start them again.

        Returns:
            Ids of the started runs.

        Raises:
            FatalError: No such switched-on automation of the owner, no such trigger in it, the
                automation itself, or the chain of calls is too deep.
        """
        ...

    def save_state(self, state: dict[str, Any]) -> None:
        """New state of the running node (JSON), e.g. a cursor of «only new since the last run».

        It is saved when the run succeeds or pauses: a failed run does not move the cursor, so
        the next run sees the same data again. A test run does not save it.
        """


class BlockSettings(BaseModel):
    """Base of block settings: user texts are kept as typed (spaces, line breaks)."""

    model_config = ConfigDict(str_strip_whitespace=False)


class BlockOutput(BaseModel):
    """Base of block outputs: data are kept as received."""

    model_config = ConfigDict(str_strip_whitespace=False)


def credential_field(title: str, credential_type: str | None = None, **kwargs: Any) -> Any:
    """Settings field with the id of a user credential (a select of credentials on the site).

    Args:
        title: Label of the field.
        credential_type: Type of the credential of this field (``None`` — ``credential_type``
            of the block); for a block with credentials of two types.
        **kwargs: Other arguments of ``pydantic.Field``.
    """
    extra: dict[str, Any] = {"x-widget": CREDENTIAL_WIDGET}
    if credential_type is not None:
        extra["x-credential-type"] = credential_type
    return Field(title=title, json_schema_extra=extra, **kwargs)


def optional_credential_field(title: str, credential_type: str) -> Any:
    """An optional credential field (``UUID | None``): a select of credentials that may be empty.

    The form sees a plain uuid string (no anyOf with null), like a required credential.
    """

    def extra(schema: dict[str, Any]) -> None:
        schema.pop("anyOf", None)
        schema.pop("default", None)
        schema.update(
            {
                "type": "string",
                "format": "uuid",
                "x-widget": CREDENTIAL_WIDGET,
                "x-credential-type": credential_type,
            }
        )

    return Field(default=None, title=title, json_schema_extra=extra)


def template_field(title: str, **kwargs: Any) -> Any:
    """Settings field that accepts ``{{ node_id.path }}`` templates (hints on the site).

    Args:
        title: Label of the field.
        **kwargs: Other arguments of ``pydantic.Field``.
    """
    return Field(title=title, json_schema_extra={"x-template": True}, **kwargs)


def choice_field(title: str, choices: dict[str, str], default: str) -> Any:
    """Settings field with a choice from a list: the form shows the titles, the value is the key.

    Args:
        title: Label of the field.
        choices: Value → title for the user.
        default: Value by default.
    """

    def extra(schema: dict[str, Any]) -> None:
        schema.pop("enum", None)
        schema["oneOf"] = [{"const": value, "title": text} for value, text in choices.items()]

    return Field(default=default, title=title, json_schema_extra=extra)


#: dict[str, str]: Texts for the user by the pydantic error type.
_VALIDATION_MESSAGES = {
    "missing": "Обязательное поле",
    "string_too_short": "Поле не заполнено",
    "string_too_long": "Слишком длинный текст",
    "string_pattern_mismatch": "Неверный формат",
    "string_type": "Ожидается текст",
    "int_parsing": "Ожидается целое число",
    "int_type": "Ожидается целое число",
    "bool_parsing": "Ожидается да/нет",
    "bool_type": "Ожидается да/нет",
    "uuid_parsing": "Выберите значение из списка",
    "uuid_type": "Выберите значение из списка",
    "list_type": "Ожидается список",
    "greater_than_equal": "Слишком маленькое значение",
    "less_than_equal": "Слишком большое значение",
}


def validation_message(error: Any) -> str:
    """Text for the user of one pydantic error.

    Args:
        error: Item of ``ValidationError.errors()``.
    """
    if error.get("type") == "value_error":
        # Message of a validator: "Value error, <text>" → "<text>".
        return str(error.get("msg", "")).removeprefix("Value error, ")
    return _VALIDATION_MESSAGES.get(error.get("type", ""), str(error.get("msg", "")))


def _fatal_from(error: ValidationError, prefix: str) -> FatalError:
    """:class:`FatalError` with the first field error of a validation."""
    first = error.errors()[0]
    where = ".".join(str(part) for part in first.get("loc", ()))
    if not where:  # a check of the whole settings, not of one field
        return FatalError(f"{prefix}: {validation_message(first)}")
    return FatalError(f"{prefix}: {where} — {validation_message(first)}")


@functools.cache
def _json_schema(
    model: type[PydanticBaseModel], mode: Literal["validation", "serialization"]
) -> dict[str, Any]:
    """JSON Schema of a model without ``$ref``; cached: models of blocks do not change."""
    return _inline_refs(model.model_json_schema(by_alias=True, mode=mode))


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Replace ``$ref`` to ``$defs`` with the definitions themselves.

    The site walks ``properties`` of a schema directly, without resolving references.
    """
    defs: dict[str, Any] = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, list):
            return [resolve(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            target = defs[node["$ref"].removeprefix("#/$defs/")]
            # Title and description of a definition are the python class name and docstring.
            target = {key: value for key, value in target.items() if key not in _CLASS_KEYS}
            extra = {key: value for key, value in node.items() if key != "$ref"}
            return resolve({**target, **extra})
        return {key: resolve(value) for key, value in node.items() if key != "$defs"}

    result: dict[str, Any] = resolve(schema)
    for key in _CLASS_KEYS:
        result.pop(key, None)
    return result


#: tuple[str, ...]: Keys pydantic fills from the class name and docstring.
_CLASS_KEYS = ("title", "description")


class Block(ABC, Generic[SettingsT, OutputT]):
    """Block of a schema.

    Attributes:
        type: Stable id of the block, ``telegram.send_message``.
        version: Version: renaming/removing a setting is a new version, the old one stays.
        category: Category in the palette.
        title: Name in the palette.
        description: What the block does.
        credential_type: Type of the credential the block needs (``None`` — none).
        ports: Outputs of the block.
        Settings: Model of settings → JSON Schema of the form.
        Output: Model of output → hints of templates.
        timeout: Timeout of one ``run`` call, seconds.
        retry: Retries after :class:`RetryableError`.
        item_template_fields: Settings fields with ``{{ item.… }}`` / ``{{ index }}`` of a list
            element: the engine leaves them to the block (``templates.ITEM_REFS``).
        history_fields: Output paths the history keeps as they are after the run
            (``found[].name``): decisions, ids, names from the settings. Not personal data
            and not texts that came from outside: the rest is kept only as sizes.
        advanced_fields: Optional settings most schemas do not need: the form hides them behind
            «+ Добавить параметр» (``x-advanced`` in :meth:`settings_schema`).
    """

    type: ClassVar[str]
    version: ClassVar[int]
    category: ClassVar[BlockCategory]
    title: ClassVar[str]
    description: ClassVar[str]
    credential_type: ClassVar[str | None] = None
    ports: ClassVar[tuple[Port, ...]] = (Port(DEFAULT_PORT, "Далее"),)
    Settings: ClassVar[builtins.type[BlockSettings]]
    Output: ClassVar[builtins.type[BlockOutput]]
    timeout: ClassVar[float] = 30.0
    retry: ClassVar[RetryPolicy] = RetryPolicy()
    item_template_fields: ClassVar[frozenset[str]] = frozenset()
    history_fields: ClassVar[frozenset[str]] = frozenset()
    advanced_fields: ClassVar[frozenset[str]] = frozenset()

    @abstractmethod
    async def run(self, settings: SettingsT, ctx: ExecutionContext) -> BlockResult[OutputT]:
        """Do the work of the block.

        Args:
            settings: Settings of the node after templates.
            ctx: Context of the run.

        Returns:
            Data of the block and the port to go on through.

        Raises:
            RetryableError: Temporary failure.
            FatalError: Permanent failure; the message goes to the user.
        """

    #: PortOptions | None: Outputs from a list in the settings (then ``ports`` are not used).
    port_options: ClassVar[PortOptions | None] = None

    @property
    def port_ids(self) -> frozenset[str]:
        """Ids of the outputs."""
        return frozenset(port.id for port in self.ports)

    def ports_for(self, settings: dict[str, Any]) -> tuple[Port, ...]:
        """Outputs of a node: fixed, or from its list setting (``case_1`` … and the extra ones)."""
        options = self.port_options
        if options is None:
            return self.ports
        items = settings.get(options.setting)
        titles = [str(item) for item in items] if isinstance(items, list) else []
        listed = tuple(
            Port(f"{options.prefix}{i + 1}", title or f"Вариант {i + 1}")
            for i, title in enumerate(titles[: options.limit])
        )
        return listed + options.extra

    def parse_settings(self, raw: dict[str, Any]) -> SettingsT:
        """Check settings of a node (after templates) by :attr:`Settings`.

        Raises:
            FatalError: Settings are wrong; the text names the field.
        """
        try:
            return cast(SettingsT, self.Settings.model_validate(raw))
        except ValidationError as error:
            raise _fatal_from(error, f"Настройки блока «{self.title}»") from error

    def history_input(self, settings: dict[str, Any]) -> dict[str, Any]:
        """Settings of a step (after templates) as the history of the run shows them.

        A block hides here what the user asked not to keep (a typed password).
        """
        return settings

    def history_output(self, output: dict[str, Any]) -> dict[str, Any]:
        """Output of a step as the history keeps it after the run is finished.

        Only :attr:`history_fields` stay as they are; texts and lists become their sizes
        (``blocks/history.py``). The full output lives only while the run goes on.
        """
        return summarize(output, self.history_fields)

    def settings_schema(self) -> dict[str, Any]:
        """JSON Schema of the settings form (built once per model, a copy is returned)."""
        schema = copy.deepcopy(_json_schema(self.Settings, "validation"))
        properties: dict[str, Any] = schema.get("properties", {})
        for name in self.advanced_fields & properties.keys():
            properties[name]["x-advanced"] = True
        return schema

    def output_schema(self) -> dict[str, Any]:
        """JSON Schema of the output (built once per model, a copy is returned)."""
        return copy.deepcopy(_json_schema(self.Output, "serialization"))

    def schema_requirement(self, settings: dict[str, Any]) -> tuple[str, str] | None:
        """A credential type the schema must have in another node for these settings.

        Args:
            settings: Settings of the node as saved (before templates).

        Returns:
            The type and the text of the problem, or ``None``.
        """
        return None

    def credential_type_for(self, field: str, settings: dict[str, Any]) -> str | None:
        """Type the credential of a field must have with these settings.

        Usually the type of the field; a block narrows it when a setting needs more (buttons
        under a message are sent only by a bot).

        Args:
            field: Settings field with a credential id.
            settings: Settings of the node as saved (before templates).
        """
        return self.credential_field_types().get(field)

    def credential_fields(self) -> list[str]:
        """Settings fields that hold credential ids."""
        return list(self.credential_field_types())

    def credential_field_types(self) -> dict[str, str | None]:
        """Settings fields with credential ids → the credential type each one needs."""
        properties: dict[str, Any] = self.settings_schema().get("properties", {})
        return {
            name: prop.get("x-credential-type", self.credential_type)
            for name, prop in properties.items()
            if prop.get("x-widget") == CREDENTIAL_WIDGET
        }


class TriggerBlock(Block[SettingsT, OutputT]):
    """Block that starts a run. Its output is the trigger payload of the run.

    Attributes:
        trigger_kind: Source of events of the trigger.
    """

    category: ClassVar[BlockCategory] = BlockCategory.TRIGGER
    trigger_kind: ClassVar[TriggerKind]

    @abstractmethod
    def matches(self, settings: SettingsT, event: TriggerEvent) -> OutputT | None:
        """Whether the event fits the settings of the trigger.

        The filter logic (chats, «only text», days…) lives here, not in the workers.

        Returns:
            Output of the trigger for the run, or ``None`` if the event does not fit.
        """

    def parse_output(self, payload: dict[str, Any]) -> OutputT:
        """Check the trigger payload of a run by :attr:`Output`.

        Raises:
            FatalError: The payload does not fit the trigger.
        """
        try:
            return cast(OutputT, self.Output.model_validate(payload))
        except ValidationError as error:
            raise _fatal_from(error, f"Данные триггера «{self.title}»") from error

    async def run(self, settings: SettingsT, ctx: ExecutionContext) -> BlockResult[OutputT]:
        """The trigger does no work in a run: it gives the payload on."""
        return BlockResult(self.parse_output(ctx.trigger_payload))


class ScheduleTriggerBlock(TriggerBlock[SettingsT, OutputT]):
    """Trigger by time: the scheduler asks for its moments (``workers/scheduler.py``)."""

    trigger_kind: ClassVar[TriggerKind] = TriggerKind.SCHEDULE

    @abstractmethod
    def next_fire_at(self, settings: SettingsT, after: datetime) -> datetime:
        """First moment of the schedule strictly after ``after`` (aware datetimes)."""


@dataclass(frozen=True)
class WaitFor:
    """What a waiting block waits for: the run pauses until the event or the deadline.

    Attributes:
        kind: Source of the event (Telegram message, reaction).
        credential_id: Bot whose updates bring the event; ``None`` — a pause without events.
        timeout: How long to wait, at most :data:`MAX_WAIT`.
    """

    kind: TriggerKind
    credential_id: UUID | None
    timeout: timedelta
    #: timedelta | None: How often a poll (:attr:`TriggerKind.POLL`) checks its source;
    #: ``None`` — a wait for an event.
    check_every: timedelta | None = None
    #: timedelta | None: «Если нет ответа — напомнить»: every so often :meth:`WaitBlock.remind`
    #: is called while nothing came (TZ-controls, этап 6); ``None`` — no reminders.
    remind_every: timedelta | None = None
    #: int: How many reminders at most (within the deadline).
    remind_times: int = 0


class WaitBlock(Block[SettingsT, OutputT]):
    """Block that pauses the run until an event (Р7): «Ждать сообщение», «Ждать реакцию».

    The engine calls :meth:`wait_for` and pauses the run (``waiting``). An event of the
    Telegram listener goes through :meth:`on_event`; when the deadline passes,
    :meth:`on_timeout` gives the result. The run then goes on from the next nodes. The waiting
    time is not part of ``RUN_TIMEOUT`` (Р8).
    """

    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    #: str | None: Setting the engine fills with a key unique for the run and the node
    #: (``<execution_id>:<node_id>``), so :meth:`on_event` tells its own events apart.
    wait_key_setting: ClassVar[str | None] = None

    async def start(self, settings: SettingsT, ctx: ExecutionContext) -> None:
        """Called once before the first pause (not when a paused run is picked up again).

        «Вопрос с кнопками» sends its message here.

        Raises:
            FatalError: The settings or the bot are wrong.
            RetryableError: A service is unavailable.
        """

    @abstractmethod
    async def wait_for(self, settings: SettingsT, ctx: ExecutionContext) -> WaitFor:
        """Subscription of the node; checks the bot belongs to the owner.

        Raises:
            FatalError: The settings or the bot are wrong.
        """

    @abstractmethod
    def on_event(self, settings: SettingsT, event: TriggerEvent) -> BlockResult[OutputT] | None:
        """Result of the node if the event fits it, else ``None``."""

    async def remind(self, settings: SettingsT, ctx: ExecutionContext) -> None:
        """«Если нет ответа — напомнить»: called every :attr:`WaitFor.remind_every` while the
        run waits (``workers/wait_reminders.py``); a failed reminder does not end the wait.

        Raises:
            FatalError: The settings or the bot are wrong.
            RetryableError: Telegram is unavailable.
        """

    @abstractmethod
    def on_timeout(self, settings: SettingsT) -> BlockResult[OutputT]:
        """Result of the node when the time is out (port :data:`TIMEOUT_PORT`)."""

    # ── waits that collect several answers («Вопросы с кнопками по списку», TZ-controls, этап 5) ──

    #: bool: The wait collects answers (:meth:`on_answer`) in its row until :meth:`on_answers`
    #: gives a result; the deadline gives :meth:`on_answers` with ``timed_out``.
    collects_answers: ClassVar[bool] = False

    def on_answer(self, settings: SettingsT, event: TriggerEvent) -> tuple[str, Any] | None:
        """One answer of the event: (key, answer). The first answer of a key is kept."""
        return None

    def on_answers(
        self, settings: SettingsT, answers: dict[str, Any], timed_out: bool
    ) -> BlockResult[OutputT] | None:
        """Result of the node from the answers so far; ``None`` — wait on."""
        return None

    async def run(self, settings: SettingsT, ctx: ExecutionContext) -> BlockResult[OutputT]:
        """A waiting block is not called directly: the engine pauses the run."""
        raise FatalError("Блок ожидания не выполняется напрямую")


class PollContext(Protocol):
    """What a polling wait may use when its check is due (``workers/wait_polls.py``).

    Attributes:
        automation_id: Automation of the run.
        execution_id: Run that waits.
        owner_id: Owner of the automation: keys are looked up for them only.
        waiting_since: When the run started to wait.
    """

    automation_id: UUID
    execution_id: UUID
    owner_id: UUID
    waiting_since: datetime

    async def explorer(self, network: Network, credential_id: UUID | None) -> ChainExplorer:
        """Explorer of a network with a key of the owner; see :class:`ExecutionContext`."""
        ...

    async def claim(self, tx_hash: str) -> bool:
        """Count a transaction for this run: ``False`` — another run of the automation has it."""
        ...


class PollingWaitBlock(WaitBlock[SettingsT, OutputT]):
    """Waiting block that checks a source by a timer: «Ждать перевод».

    :meth:`wait_for` returns ``WaitFor(TriggerKind.POLL, …, check_every=…)``; the worker of polls
    calls :meth:`poll` every ``check_every`` until it gives a result or the deadline comes
    (:meth:`on_timeout`).
    """

    @abstractmethod
    async def poll(self, settings: SettingsT, ctx: PollContext) -> BlockResult[OutputT] | None:
        """Check the source once.

        Returns:
            Result of the node if what it waits for is there, else ``None``.

        Raises:
            RetryableError: The source is unavailable: the next check tries again.
            FatalError: The settings or the key are wrong: the next check tries again too,
                the deadline ends the wait.
        """

    def on_event(self, settings: SettingsT, event: TriggerEvent) -> BlockResult[OutputT] | None:
        """A poll gets no events."""
        return None
