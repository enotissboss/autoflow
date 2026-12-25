"""Client of the login bot: sends messages to users and admins.

Only sends: polling of the login bot runs in the ``authbot`` process. Bots of user
automations are a different thing (stage 7).
"""

from dataclasses import dataclass

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiohttp import ClientError

from allautimize.core.logger import get_logger

__all__ = ["Avatar", "LoginBotAvatars", "LoginBotNotifier", "NotificationButton"]

logger = get_logger(__name__)

#: int: Timeout of one request to Telegram, seconds.
REQUEST_TIMEOUT = 10


@dataclass(frozen=True)
class NotificationButton:
    """Inline button under a message: text and ``callback_data``."""

    text: str
    callback_data: str


class LoginBotNotifier:
    """Sends notifications through the login bot.

    A notification is secondary to the action that caused it (approve, block): if Telegram
    is unavailable or the user blocked the bot, the error is logged and the action stays done.
    """

    def __init__(self, bot: Bot | None) -> None:
        """Init notifier.

        Args:
            bot: Bot with the login bot token; ``None`` if the token is not set —
                then notifications are only logged.
        """
        self._bot = bot

    @staticmethod
    def create_bot(token: str) -> Bot | None:
        """Create the aiogram bot for the token, ``None`` for an empty token."""
        if not token:
            return None
        return Bot(token=token, default=DefaultBotProperties(parse_mode=None))

    async def send(
        self,
        telegram_id: int,
        text: str,
        buttons: list[NotificationButton] | None = None,
    ) -> bool:
        """Send a message.

        Args:
            telegram_id: Recipient.
            text: Text without markup.
            buttons: Inline buttons in one row.

        Returns:
            ``True`` if Telegram accepted the message.
        """
        context = {"telegram_id": telegram_id}
        if self._bot is None:
            logger.warning(
                "Login bot token is not set, notification is not sent.",
                extra={"context": context},
            )
            return False
        markup = None
        if buttons:
            markup = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(text=b.text, callback_data=b.callback_data)
                        for b in buttons
                    ]
                ],
            )
        try:
            await self._bot.send_message(
                telegram_id, text, reply_markup=markup, request_timeout=REQUEST_TIMEOUT
            )
        except TelegramAPIError as exc:
            logger.warning(
                "Notification is not delivered.",
                extra={"context": {**context, "error": repr(exc)}},
            )
            return False
        return True

    async def close(self) -> None:
        """Close the HTTP session of the bot."""
        if self._bot is not None:
            await self._bot.session.close()


@dataclass(frozen=True)
class Avatar:
    """Profile photo of a Telegram user: bytes and their content type."""

    content: bytes
    content_type: str


class LoginBotAvatars:
    """Profile photos of users through the login bot.

    The Bot API gives profile pictures only as photos (``UserProfilePhotos`` → ``PhotoSize``):
    an animated avatar comes as its static frame. Files are downloaded on the server,
    the token and file URLs never reach the browser.
    """

    def __init__(self, bot: Bot | None) -> None:
        """Init avatars client.

        Args:
            bot: Bot with the login bot token; ``None`` if the token is not set.
        """
        self._bot = bot

    async def fetch(self, telegram_id: int) -> Avatar | None:
        """Download the current profile photo in the biggest size.

        Args:
            telegram_id: User.

        Returns:
            The photo; ``None`` if there is no photo, privacy hides it or Telegram failed
            (the error is logged: an avatar is decoration, the page works without it).
        """
        if self._bot is None:
            return None
        context = {"telegram_id": telegram_id}
        try:
            photos = await self._bot.get_user_profile_photos(
                telegram_id, limit=1, request_timeout=REQUEST_TIMEOUT
            )
            if not photos.photos or not photos.photos[0]:
                return None
            biggest = max(photos.photos[0], key=lambda p: p.width * p.height)
            data = await self._bot.download(biggest.file_id, timeout=REQUEST_TIMEOUT)
        except (TelegramAPIError, ClientError, TimeoutError) as exc:
            logger.warning(
                "Profile photo is not loaded.",
                extra={"context": {**context, "error": repr(exc)}},
            )
            return None
        if data is None:
            return None
        # Фото профиля в Telegram — всегда JPEG.
        return Avatar(content=data.read(), content_type="image/jpeg")

    async def close(self) -> None:
        """Close the HTTP session of the bot."""
        if self._bot is not None:
            await self._bot.session.close()
