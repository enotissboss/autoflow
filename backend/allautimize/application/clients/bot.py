"""Telegram bots of user credentials: creating the bots and their functions.

The one wrapper over the Telegram Bot API for the bots of users (the login bot has its own
``login_bot.py``):

- :class:`TelegramBots` creates and keeps one ``aiogram.Bot`` per token and closes them
  when the process stops;
- :class:`TelegramBotClient` has the functions of a bot. Every method gets the bot and
  the parameters, has an explicit timeout and translates aiogram errors into
  :class:`RetryableError` / :class:`FatalError` with texts for the user.

Blocks do not import this module: they get a bot through ``ExecutionContext.telegram``
(CLAUDE.md §8), which binds a bot of a credential to the client.
"""

import hashlib
from dataclasses import dataclass
from typing import Any

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramConflictError,
    TelegramEntityTooLarge,
    TelegramForbiddenError,
    TelegramMigrateToChat,
    TelegramNetworkError,
    TelegramNotFound,
    TelegramRetryAfter,
    TelegramServerError,
    TelegramUnauthorizedError,
)
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReactionTypeEmoji,
    ReplyParameters,
    User,
)
from aiogram.utils.token import TokenValidationError

from allautimize.application.blocks.base import BlockError, FatalError, RetryableError
from allautimize.core.logger import get_logger

__all__ = ["TelegramBots", "TelegramBotClient", "TelegramUpdate", "REQUEST_TIMEOUT"]

logger = get_logger(__name__)

#: int: Timeout of one request to Telegram, seconds.
REQUEST_TIMEOUT = 15
#: str: Name of a JPEG sent as a file (a screenshot of «Действия на сайте»).
PHOTO_FILENAME = "screenshot.jpg"
#: int: Biggest file a bot may download (Bot API limit), bytes.
MAX_DOWNLOAD = 20 * 1024 * 1024
#: int: Timeout of a file download, seconds.
DOWNLOAD_TIMEOUT = 60
#: list[str]: Updates the bots of users receive: messages, and reactions (the bot must be an
#: admin of the group to get them).
ALLOWED_UPDATES = ["message", "edited_message", "message_reaction", "callback_query"]


@dataclass(frozen=True)
class TelegramUpdate:
    """Update of a bot.

    Attributes:
        update_id: Id of the update: the next ``offset`` is ``update_id + 1``.
        message: Bot API ``Message`` as JSON (``from``, ``chat``, ``text``…), ``None`` for
            updates of other kinds.
        reaction: Bot API ``MessageReactionUpdated`` as JSON (``chat``, ``message_id``,
            ``user``, ``new_reaction``), ``None`` for updates of other kinds.
    """

    update_id: int
    message: dict[str, Any] | None
    reaction: dict[str, Any] | None = None
    #: dict[str, Any] | None: Bot API ``CallbackQuery`` (a button under a message was pressed).
    callback: dict[str, Any] | None = None
    #: str: Stable id of the event for unique runs; empty — ``update_id`` (bots). Accounts
    #: number their updates anew after a restart, so theirs is ``u<chat>_<message>``.
    key: str = ""
    #: dict[str, Any] | None: Bot API ``Message`` that was edited (TZ-aurora, этап 4): only the
    #: triggers that ask for edits get it; the waits and the albums do not.
    edited: dict[str, Any] | None = None

    @property
    def dedup(self) -> str:
        """Id of the event in the keys of unique runs."""
        return self.key or str(self.update_id)


class TelegramBots:
    """Bots of the process: one ``aiogram.Bot`` (and one HTTP session) per token."""

    def __init__(self) -> None:
        """Init an empty set of bots."""
        self._bots: dict[str, Bot] = {}

    def get(self, token: str) -> Bot:
        """Bot of a token; created on first use.

        Args:
            token: Token of the bot from @BotFather.

        Raises:
            FatalError: The token is not a bot token.
        """
        # The key is a hash: the token itself does not stay in one more place.
        key = hashlib.sha256(token.encode()).hexdigest()
        bot = self._bots.get(key)
        if bot is None:
            try:
                bot = Bot(token=token, default=DefaultBotProperties(parse_mode=None))
            except TokenValidationError as error:
                raise FatalError("Неверный формат токена бота") from error
            self._bots[key] = bot
        return bot

    async def close(self) -> None:
        """Close the HTTP sessions of all bots."""
        for bot in self._bots.values():
            await bot.session.close()
        self._bots.clear()


class TelegramBotClient:
    """Functions of the bots of users. No state: the bot comes with every call."""

    async def get_me(self, bot: Bot) -> str | None:
        """``getMe``: check the token of the bot.

        Returns:
            Username of the bot without ``@``.

        Raises:
            FatalError: Telegram does not accept the token.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        return (await self.get_me_info(bot)).username

    async def get_me_info(self, bot: Bot) -> User:
        """``getMe`` with all fields: name, rights in groups.

        Raises:
            FatalError: Telegram does not accept the token.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        try:
            me = await bot.get_me(request_timeout=REQUEST_TIMEOUT)
        except (TelegramUnauthorizedError, TelegramNotFound) as error:
            # На getMe 404 — тоже неверный токен (у «чужих» ошибок свой текст в _block_error).
            raise FatalError("Telegram не принял токен: бот не найден или токен отозван") from error
        except TelegramAPIError as error:
            raise _block_error(error) from error
        return me

    async def send_message(
        self,
        bot: Bot,
        chat_id: int | str,
        text: str,
        reply_to_message_id: int | None = None,
        buttons: list[tuple[str, str]] | None = None,
        thread_id: int | None = None,
    ) -> int:
        """Send a plain text message (without markup), optionally with buttons under it.

        Args:
            bot: Bot that sends.
            chat_id: Id of the chat (groups are negative) or ``@username`` of a channel.
            text: Text of the message.
            reply_to_message_id: Message to reply to; if it is deleted, the message is
                sent without the reply.
            buttons: (text, callback data) of inline buttons, one button per row.
            thread_id: Topic of a supergroup (``None`` — the chat itself).

        Returns:
            Id of the sent message.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: Telegram rejected the request.
        """
        reply = (
            ReplyParameters(message_id=reply_to_message_id, allow_sending_without_reply=True)
            if reply_to_message_id is not None
            else None
        )
        markup = (
            InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text=t, callback_data=d)] for t, d in buttons
                ]
            )
            if buttons
            else None
        )
        try:
            message = await bot.send_message(
                chat_id=chat_id,
                text=text,
                reply_parameters=reply,
                reply_markup=markup,
                message_thread_id=thread_id,
                request_timeout=REQUEST_TIMEOUT,
            )
        except TelegramAPIError as error:
            raise _block_error(error) from error
        return message.message_id

    async def send_photo(
        self,
        bot: Bot,
        chat_id: int | str,
        photo: str | bytes,
        caption: str = "",
        thread_id: int | None = None,
    ) -> int:
        """Send a photo by its ``file_id`` (a photo the bot received or sent before), or a JPEG
        file (a screenshot of a run).

        Returns:
            Id of the sent message.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: Telegram rejected the request (no chat, wrong file_id…).
        """
        try:
            message = await bot.send_photo(
                chat_id=chat_id,
                photo=(
                    BufferedInputFile(photo, filename=PHOTO_FILENAME)
                    if isinstance(photo, bytes)
                    else photo
                ),
                caption=caption or None,
                message_thread_id=thread_id,
                request_timeout=REQUEST_TIMEOUT,
            )
        except TelegramAPIError as error:
            if (
                isinstance(error, TelegramBadRequest)
                and isinstance(photo, str)
                and "file" in error.message.lower()
            ):
                raise FatalError("Фото не найдено: file_id должен быть от этого же бота") from error
            raise _block_error(error) from error
        return message.message_id

    async def edit_message_text(
        self, bot: Bot, chat_id: int | str, message_id: int, text: str
    ) -> None:
        """Change the text of a message of the bot.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: No such message of the bot, or the text is the same.
        """
        try:
            await bot.edit_message_text(
                text=text, chat_id=chat_id, message_id=message_id, request_timeout=REQUEST_TIMEOUT
            )
        except TelegramAPIError as error:
            if isinstance(error, TelegramBadRequest) and "not modified" in error.message.lower():
                return  # the same text: nothing to change
            if (
                isinstance(error, TelegramBadRequest)
                and "message to edit not found" in error.message.lower()
            ):
                raise FatalError(
                    "Сообщение не найдено: менять можно только сообщения бота"
                ) from error
            raise _block_error(error) from error

    async def delete_message(self, bot: Bot, chat_id: int | str, message_id: int) -> None:
        """Delete a message (the bot needs the right to delete messages of others).

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: No such message or no right to delete it.
        """
        try:
            await bot.delete_message(
                chat_id=chat_id, message_id=message_id, request_timeout=REQUEST_TIMEOUT
            )
        except TelegramAPIError as error:
            if (
                isinstance(error, TelegramBadRequest)
                and "can't be deleted" in error.message.lower()
            ):
                raise FatalError(
                    "Не удалось удалить: у бота нет права удалять сообщения или им больше 48 часов"
                ) from error
            raise _block_error(error) from error

    async def set_reaction(self, bot: Bot, chat_id: int | str, message_id: int, emoji: str) -> None:
        """Put a reaction of the bot on a message; an empty emoji removes it.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: Telegram rejected the reaction (not an allowed emoji…).
        """
        reaction = [ReactionTypeEmoji(emoji=emoji)] if emoji else []
        try:
            await bot.set_message_reaction(
                chat_id=chat_id,
                message_id=message_id,
                reaction=reaction,
                request_timeout=REQUEST_TIMEOUT,
            )
        except TelegramAPIError as error:
            if (
                isinstance(error, TelegramBadRequest)
                and "reaction_invalid" in error.message.lower()
            ):
                raise FatalError(
                    f"Telegram не принимает реакцию «{emoji}»: выберите другую"
                ) from error
            raise _block_error(error) from error

    async def copy_message(
        self, bot: Bot, chat_id: int | str, from_chat_id: int | str, message_id: int
    ) -> int:
        """Copy a message to another chat (photos too), without «Переслано от».

        Returns:
            Id of the new message.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: No such message or chat.
        """
        try:
            copied = await bot.copy_message(
                chat_id=chat_id,
                from_chat_id=from_chat_id,
                message_id=message_id,
                request_timeout=REQUEST_TIMEOUT,
            )
        except TelegramAPIError as error:
            raise _block_error(error) from error
        return copied.message_id

    async def answer_callback(self, bot: Bot, callback_id: str) -> None:
        """Tell Telegram the button press was received (the button stops «loading»).

        Errors are ignored: a late answer only leaves the clock on the button.
        """
        try:
            await bot.answer_callback_query(callback_id, request_timeout=REQUEST_TIMEOUT)
        except TelegramAPIError as error:
            logger.info("Callback answer failed.", extra={"context": {"error": repr(error)}})

    async def download_file(self, bot: Bot, file_id: str) -> bytes:
        """Download a file the bot received, up to :data:`MAX_DOWNLOAD` (the Bot API limit).

        The download link contains the bot token: it never leaves this method.

        Raises:
            RetryableError: Telegram is unavailable.
            FatalError: No such file of this bot, or it is too big.
        """
        try:
            file = await bot.get_file(file_id, request_timeout=REQUEST_TIMEOUT)
        except TelegramAPIError as error:
            if isinstance(error, TelegramBadRequest):
                raise FatalError("Файл не найден: file_id должен быть от этого же бота") from error
            raise _block_error(error) from error
        if (file.file_size or 0) > MAX_DOWNLOAD or not file.file_path:
            raise FatalError("Файл больше 20 МБ: Telegram не отдаёт ботам такие файлы")
        try:
            data = await bot.download_file(file.file_path, timeout=DOWNLOAD_TIMEOUT)
        except TelegramAPIError as error:
            raise _block_error(error) from error
        except (OSError, TimeoutError) as error:
            raise RetryableError("Не удалось скачать файл из Telegram") from error
        if data is None:
            raise RetryableError("Не удалось скачать файл из Telegram")
        return data.read()

    async def get_updates(self, bot: Bot, offset: int | None, timeout: int) -> list[TelegramUpdate]:
        """Receive new messages of the bot (long polling).

        Only one process may poll a bot: a second one gets :class:`FatalError` (conflict).
        In groups a bot sees all messages only with privacy mode off (@BotFather →
        /setprivacy → Disable), otherwise only commands, replies and mentions.

        Args:
            bot: Bot to poll.
            offset: ``update_id`` of the last handled update + 1; ``None`` — from the oldest
                one Telegram keeps.
            timeout: How long Telegram waits for a new update, seconds.

        Returns:
            Updates in the order of ``update_id``; empty if nothing came in ``timeout``.

        Raises:
            RetryableError: Telegram is unavailable or asks to wait.
            FatalError: The token is revoked, or the bot is polled somewhere else.
        """
        try:
            updates = await bot.get_updates(
                offset=offset,
                timeout=timeout,
                allowed_updates=ALLOWED_UPDATES,
                request_timeout=timeout + REQUEST_TIMEOUT,
            )
        except TelegramAPIError as error:
            raise _block_error(error) from error
        return [
            TelegramUpdate(
                update_id=update.update_id,
                message=(
                    update.message.model_dump(mode="json", by_alias=True, exclude_none=True)
                    if update.message is not None
                    else None
                ),
                reaction=(
                    update.message_reaction.model_dump(
                        mode="json", by_alias=True, exclude_none=True
                    )
                    if update.message_reaction is not None
                    else None
                ),
                callback=(
                    update.callback_query.model_dump(mode="json", by_alias=True, exclude_none=True)
                    if update.callback_query is not None
                    else None
                ),
                edited=(
                    update.edited_message.model_dump(mode="json", by_alias=True, exclude_none=True)
                    if update.edited_message is not None
                    else None
                ),
            )
            for update in updates
        ]


def _forbidden(message: str) -> FatalError:
    """Text of «Forbidden»: whom the bot may not write to and why."""
    text = message.lower()
    if "initiate conversation" in text:
        return FatalError("Человек не начинал диалог с ботом: пусть откроет бота и нажмёт «Старт»")
    if "blocked by the user" in text:
        return FatalError("Человек заблокировал бота")
    if "deactivated" in text:
        return FatalError("Аккаунт человека удалён")
    return FatalError("Бот не может писать в этот чат: его заблокировали или удалили из чата")


def _block_error(error: TelegramAPIError) -> BlockError:
    """Error of a block for an aiogram error, with a text for the user."""
    if isinstance(error, TelegramRetryAfter):
        return RetryableError("Telegram просит подождать", retry_after=error.retry_after)
    if isinstance(error, (TelegramNetworkError, TelegramServerError)):
        return RetryableError("Telegram недоступен")
    if isinstance(error, TelegramUnauthorizedError):
        return FatalError("Telegram не принял токен бота: бот удалён или токен отозван")
    if isinstance(error, TelegramForbiddenError):
        return _forbidden(error.message)
    if isinstance(error, TelegramMigrateToChat):
        return FatalError(
            f"Группа стала супергруппой — укажите новый ID чата: {error.migrate_to_chat_id}"
        )
    if isinstance(error, TelegramConflictError):
        return FatalError(
            "Бот уже получает сообщения в другом месте (другая программа или webhook)"
        )
    if isinstance(error, TelegramEntityTooLarge):
        return FatalError("Слишком большие данные для Telegram")
    if isinstance(error, (TelegramBadRequest, TelegramNotFound)):
        if "chat not found" in error.message.lower():
            return FatalError("Чат не найден: проверьте ID чата и что бот добавлен в чат")
        return FatalError(f"Telegram отклонил запрос: {error.message}")
    logger.warning("Unexpected Telegram error.", extra={"context": {"error": repr(error)}})
    return FatalError(f"Ошибка Telegram: {error.message}")
