"""Profile photos: client over a mocked Telegram and the service cache.

Without new dependencies — standard ``unittest``. Run from ``backend``:
``uv run python -m unittest discover -s tests``.
"""

import io
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import GetUserProfilePhotos
from aiogram.types import PhotoSize, UserProfilePhotos

from allautimize.application.clients.login_bot import Avatar, LoginBotAvatars
from allautimize.application.services.avatars import AvatarService


def _size(file_id: str, side: int) -> PhotoSize:
    return PhotoSize(file_id=file_id, file_unique_id=file_id, width=side, height=side)


def _bot(photos: list[list[PhotoSize]]) -> MagicMock:
    bot = MagicMock()
    bot.get_user_profile_photos = AsyncMock(
        return_value=UserProfilePhotos(total_count=len(photos), photos=photos)
    )
    bot.download = AsyncMock(return_value=io.BytesIO(b"jpeg-bytes"))
    return bot


class LoginBotAvatarsTest(unittest.IsolatedAsyncioTestCase):
    async def test_biggest_size_is_downloaded(self) -> None:
        bot = _bot([[_size("small", 160), _size("big", 640), _size("mid", 320)]])
        avatar = await LoginBotAvatars(bot).fetch(42)
        self.assertEqual(avatar, Avatar(content=b"jpeg-bytes", content_type="image/jpeg"))
        bot.get_user_profile_photos.assert_awaited_once()
        self.assertEqual(bot.get_user_profile_photos.await_args.args[0], 42)
        self.assertEqual(bot.download.await_args.args[0], "big")

    async def test_no_photo(self) -> None:
        bot = _bot([])
        self.assertIsNone(await LoginBotAvatars(bot).fetch(42))
        bot.download.assert_not_awaited()

    async def test_telegram_error_is_not_raised(self) -> None:
        bot = _bot([])
        bot.get_user_profile_photos.side_effect = TelegramNetworkError(
            method=GetUserProfilePhotos(user_id=42), message="timeout"
        )
        self.assertIsNone(await LoginBotAvatars(bot).fetch(42))

    async def test_without_token(self) -> None:
        self.assertIsNone(await LoginBotAvatars(None).fetch(42))


class AvatarServiceTest(unittest.IsolatedAsyncioTestCase):
    async def test_cache(self) -> None:
        client = MagicMock()
        photo = Avatar(content=b"x", content_type="image/jpeg")
        client.fetch = AsyncMock(side_effect=[photo, None])
        service = AvatarService(client)
        with patch("allautimize.application.services.avatars.time.monotonic", return_value=0):
            self.assertEqual(await service.get(1), photo)
            self.assertEqual(await service.get(1), photo)
        self.assertEqual(client.fetch.await_count, 1)
        # Срок вышел — спрашиваем Telegram снова; «нет фото» тоже запоминается.
        with patch(
            "allautimize.application.services.avatars.time.monotonic",
            return_value=AvatarService.TTL + 1,
        ):
            self.assertIsNone(await service.get(1))
            self.assertIsNone(await service.get(1))
        self.assertEqual(client.fetch.await_count, 2)


if __name__ == "__main__":
    unittest.main()
