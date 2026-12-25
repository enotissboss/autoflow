"""Telegram actions with existing messages: edit, delete, react, forward (ТЗ «блоки», этап Г)."""

import re
from typing import ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    TelegramClient,
    template_field,
)
from allautimize.application.blocks.telegram.base import (
    TelegramActionBlock,
    TelegramBotSettings,
    chat_field,
    person_field,
    target_chat,
    to_field,
)
from allautimize.application.blocks.telegram.send_message import MAX_TEXT_LENGTH
from allautimize.application.blocks.values import ListValue, list_template_field

__all__ = [
    "EditMessage",
    "EditMessageSettings",
    "DeleteMessage",
    "DeleteMessageSettings",
    "SetReaction",
    "SetReactionSettings",
    "ForwardMessage",
    "ForwardMessageSettings",
    "chat_of",
    "message_id_of",
]

#: re.Pattern: numeric chat id (groups are negative).
_NUMERIC_CHAT = re.compile(r"^-?\d+$")


def chat_of(value: str) -> int | str:
    """Chat id: a number (groups are negative) or @username of a channel.

    Raises:
        FatalError: Empty.
    """
    value = value.strip()
    if not value:
        raise FatalError("Не указан чат")
    return int(value) if _NUMERIC_CHAT.match(value) else value


def message_id_of(value: str) -> int:
    """Message id from settings or data.

    Raises:
        FatalError: Not a message id.
    """
    value = value.strip()
    if not value.isdigit():
        raise FatalError(f"«{value[:40] or 'пусто'}» — не ID сообщения")
    return int(value)


class _MessageSettings(TelegramBotSettings):
    chat_id: str = template_field(
        "В каком чате", min_length=1, examples=["{{ n1.message.chat.id }}"]
    )
    message_id: str = template_field(
        "Какое сообщение", min_length=1, examples=["{{ n3.message_id }}"]
    )


class EditMessageSettings(_MessageSettings):
    """Settings of ``telegram.edit_message``."""

    text: str = template_field("Новый текст", min_length=1, max_length=MAX_TEXT_LENGTH)


class MessageOutput(BlockOutput):
    """Output of the actions with a message."""

    message_id: int = Field(title="ID сообщения")


class EditMessage(TelegramActionBlock[EditMessageSettings, MessageOutput]):
    """Changes the text of a message of the bot, e.g. «Заявка принята ✅»."""

    type: ClassVar[str] = "telegram.edit_message"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Изменить сообщение в Telegram"
    description: ClassVar[str] = "Меняет текст своего сообщения, например на «Заявка принята ✅»."
    Settings = EditMessageSettings
    Output = MessageOutput

    async def call(
        self, bot: TelegramClient, settings: EditMessageSettings, ctx: ExecutionContext
    ) -> BlockResult[MessageOutput]:
        """Edit the message."""
        message_id = message_id_of(settings.message_id)
        await bot.edit_message_text(chat_of(settings.chat_id), message_id, settings.text)
        return BlockResult(MessageOutput(message_id=message_id))


class DeleteMessageSettings(_MessageSettings):
    """Settings of ``telegram.delete_message``."""


class DeleteMessage(TelegramActionBlock[DeleteMessageSettings, MessageOutput]):
    """Deletes a message in a chat (to delete messages of others the bot must be an admin)."""

    type: ClassVar[str] = "telegram.delete_message"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Удалить сообщение в Telegram"
    description: ClassVar[str] = (
        "Удаляет сообщение в чате (чужие — если бот или аккаунт админ с правом удаления)."
    )
    Settings = DeleteMessageSettings
    Output = MessageOutput

    async def call(
        self, bot: TelegramClient, settings: DeleteMessageSettings, ctx: ExecutionContext
    ) -> BlockResult[MessageOutput]:
        """Delete the message."""
        message_id = message_id_of(settings.message_id)
        await bot.delete_message(chat_of(settings.chat_id), message_id)
        return BlockResult(MessageOutput(message_id=message_id))


class SetReactionSettings(_MessageSettings):
    """Settings of ``telegram.set_reaction``: one message, or several (optional: version 1)."""

    message_id: str = template_field(
        "Какое сообщение", default="", examples=["{{ n3.message_id }}"]
    )
    message_ids: ListValue = list_template_field(
        "Или несколько сообщений",
        default_factory=list,
        examples=["{{ n3.message_ids }}"],
        description="Список ID — реакция на каждое; пустой список — ничего не делать",
    )
    emoji: str = Field(
        default="👍", max_length=8, title="Реакция (пусто — убрать)", examples=["👀", "✅"]
    )


class SetReaction(TelegramActionBlock[SetReactionSettings, MessageOutput]):
    """The bot puts an emoji on a message: «увидел», «сделано»."""

    type: ClassVar[str] = "telegram.set_reaction"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"message_ids"})
    title: ClassVar[str] = "Поставить реакцию в Telegram"
    description: ClassVar[str] = "Бот ставит эмодзи на сообщение: «увидел», «сделано»."
    Settings = SetReactionSettings
    Output = MessageOutput

    async def call(
        self, bot: TelegramClient, settings: SetReactionSettings, ctx: ExecutionContext
    ) -> BlockResult[MessageOutput]:
        """React to the message, or to each of the list.

        A message of the list that cannot get the reaction (deleted, no right) is skipped: the
        others still get theirs.

        Raises:
            FatalError: Neither a message nor a list; Telegram rejected the only message.
        """
        chat = chat_of(settings.chat_id)
        emoji = settings.emoji.strip()
        if not str(settings.message_id).strip():
            ids = [message_id_of(str(i)) for i in settings.message_ids]
            for message_id in ids:
                try:
                    await bot.set_reaction(chat, message_id, emoji)
                except FatalError:
                    continue
            return BlockResult(MessageOutput(message_id=ids[0] if ids else 0))
        message_id = message_id_of(settings.message_id)
        await bot.set_reaction(chat, message_id, emoji)
        return BlockResult(MessageOutput(message_id=message_id))


class ForwardMessageSettings(_MessageSettings):
    """Settings of ``telegram.forward_message``: from which chat, which message, to which chat."""

    to: str = to_field()
    to_chat_id: str = chat_field("Куда переслать (чат)", ["-1001234567890"])
    person: str = person_field()


class ForwardMessage(TelegramActionBlock[ForwardMessageSettings, MessageOutput]):
    """Copies a message to another chat, with its photo."""

    type: ClassVar[str] = "telegram.forward_message"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Переслать сообщение в Telegram"
    description: ClassVar[str] = "Копирует сообщение в другой чат вместе с фото."
    Settings = ForwardMessageSettings
    Output = MessageOutput

    async def call(
        self, bot: TelegramClient, settings: ForwardMessageSettings, ctx: ExecutionContext
    ) -> BlockResult[MessageOutput]:
        """Copy the message; the output is the id of the copy."""
        copied = await bot.copy_message(
            await target_chat(bot, settings.to, settings.to_chat_id, settings.person, ctx),
            chat_of(settings.chat_id),
            message_id_of(settings.message_id),
        )
        return BlockResult(MessageOutput(message_id=copied))
