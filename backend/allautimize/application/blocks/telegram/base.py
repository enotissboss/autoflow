"""Base of the Telegram blocks: a bot or an account of a user credential and one call of it.

A Telegram action block is thin: its ``Settings`` (form) and ``Output`` (data for the next
nodes) plus :meth:`TelegramActionBlock.call` with one function of the bot. The bot comes
from ``ExecutionContext.telegram`` (CLAUDE.md §8); the block does not know how it is made.
"""

import re
from abc import abstractmethod
from typing import Any, ClassVar, TypeVar
from uuid import UUID

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    TelegramClient,
    choice_field,
    credential_field,
)
from allautimize.application.blocks.credential_kinds import (
    TELEGRAM_BOT_CREDENTIAL,
    TELEGRAM_CREDENTIAL,
    TELEGRAM_USER_CREDENTIAL,
)

__all__ = [
    "TELEGRAM_BOT_CREDENTIAL",
    "TELEGRAM_USER_CREDENTIAL",
    "TELEGRAM_CREDENTIAL",
    "TelegramBotSettings",
    "TelegramOnlyBotSettings",
    "TelegramActionBlock",
    "RECIPIENTS",
    "to_field",
    "chat_field",
    "person_field",
    "author_of",
    "target_chat",
    "chat_ref",
]


class TelegramBotSettings(BlockSettings):
    """Settings of every Telegram block: the bot (or the account) of a user credential."""

    credential_id: UUID = credential_field("Бот или аккаунт")


TelegramSettingsT = TypeVar("TelegramSettingsT", bound=TelegramBotSettings)
TelegramOutputT = TypeVar("TelegramOutputT", bound=BlockOutput)


class TelegramActionBlock(Block[TelegramSettingsT, TelegramOutputT]):
    """Action with a bot or an account (userbot) of a user credential."""

    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    credential_type: ClassVar[str | None] = TELEGRAM_CREDENTIAL

    async def run(
        self, settings: TelegramSettingsT, ctx: ExecutionContext
    ) -> BlockResult[TelegramOutputT]:
        """Get the bot of the credential and call it.

        Raises:
            RetryableError: Telegram is unavailable.
            FatalError: No such credential, or Telegram rejected the request.
        """
        bot = await ctx.telegram(settings.credential_id)
        return await self.call(bot, settings, ctx)

    @abstractmethod
    async def call(
        self, bot: TelegramClient, settings: TelegramSettingsT, ctx: ExecutionContext
    ) -> BlockResult[TelegramOutputT]:
        """One function of the bot.

        Args:
            bot: Bot of ``settings.credential_id``.
            settings: Settings of the node after templates.
            ctx: Context of the run.

        Returns:
            Data of the block and the port to go on through.
        """


class TelegramOnlyBotSettings(TelegramBotSettings):
    """Settings of a block only a bot can do: buttons, reactions received (not an account)."""

    credential_id: UUID = credential_field("Бот")


#: dict[str, str]: «Куда» of the send blocks: a chat, or a person in private.
RECIPIENTS = {
    "chat": "В чат или канал",
    "author": "Лично автору сообщения",
    "person": "Лично человеку",
}
#: re.Pattern: A numeric id (groups are negative).
_NUMERIC = re.compile(r"^-?\d+$")


def to_field() -> Any:
    """«Куда»: a chat, the author of the message in private, or a person by @username or id."""
    return choice_field("Куда", RECIPIENTS, "chat")


def chat_field(title: str, examples: list[str]) -> Any:
    """The chat of «В чат или канал» (hidden for a private message)."""
    return Field(
        default="",
        title=title,
        examples=examples,
        description="Число (группы — с минусом) или @username канала",
        json_schema_extra={"x-template": True, "x-show-if": {"to": "chat"}},
    )


def person_field() -> Any:
    """The person of «Лично человеку»: @username or a Telegram id."""
    return Field(
        default="",
        title="Кому: @username или ID",
        examples=["@ivan", "{{ n1.message.from.id }}"],
        description="Бот пишет только тем, кто уже начинал с ним диалог",
        json_schema_extra={"x-template": True, "x-show-if": {"to": "person"}},
    )


def author_of(payload: dict[str, Any]) -> int:
    """Telegram id of the author of the message (or of the button press) that started the run.

    Raises:
        FatalError: The run was not started by a message or a button.
    """
    message = payload.get("message")
    sender = (message.get("from") if isinstance(message, dict) else None) or payload.get("from")
    user_id = sender.get("id") if isinstance(sender, dict) else None
    if not isinstance(user_id, int) or user_id <= 0:
        raise FatalError(
            "«Лично автору» работает, когда автоматизацию запустило сообщение или нажатие кнопки"
        )
    return user_id


def chat_ref(value: str) -> int | str:
    """A chat of the settings: a number — its ID, else ``@username`` or the exact title."""
    text = str(value).strip()
    return int(text) if _NUMERIC.match(text) else text


async def target_chat(
    client: TelegramClient, to: str, chat_id: str, person: str, ctx: ExecutionContext
) -> int | str:
    """Where to send: the chat of the settings, or a private chat with a person.

    Raises:
        FatalError: No chat, no person, or a bot does not know the person.
    """
    if to == "author":
        return author_of(ctx.trigger_payload)
    if to == "person":
        value = str(person).strip()
        if not value:
            raise FatalError("Не указано, кому написать: @username или ID")
        if _NUMERIC.match(value):
            return int(value)
        if not re.match(r"^@?[A-Za-z0-9_]{4,32}$", value):
            raise FatalError(f"«{value[:40]}» — не @username и не ID")
        return await client.user_chat(value)
    value = str(chat_id).strip()
    if not value:
        raise FatalError("Не указан чат")
    return int(value) if _NUMERIC.match(value) else value
