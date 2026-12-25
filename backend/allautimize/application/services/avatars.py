"""Profile photos of users for the site, with a short in-memory cache."""

import time
from collections import OrderedDict

from allautimize.application.clients.login_bot import Avatar, LoginBotAvatars

__all__ = ["AvatarService"]


class AvatarService:
    """Profile photos from Telegram.

    One object per API process (``Scope.APP``): the cache lives in it. A missing photo is
    cached shorter, so a newly set photo appears soon.
    """

    #: int: How long a found photo is kept, seconds (also ``Cache-Control`` of the response).
    TTL = 3600
    #: int: How long "no photo" is kept, seconds.
    MISS_TTL = 300
    #: int: How many users are kept at most; the oldest are dropped first.
    MAX_ENTRIES = 500

    def __init__(self, avatars: LoginBotAvatars) -> None:
        """Init service.

        Args:
            avatars: Login bot client for profile photos.
        """
        self._avatars = avatars
        self._cache: OrderedDict[int, tuple[float, Avatar | None]] = OrderedDict()

    async def get(self, telegram_id: int) -> Avatar | None:
        """Profile photo of the user.

        Args:
            telegram_id: User.

        Returns:
            The photo or ``None`` if there is none (or it is hidden).
        """
        now = time.monotonic()
        cached = self._cache.get(telegram_id)
        if cached is not None and cached[0] > now:
            return cached[1]
        avatar = await self._avatars.fetch(telegram_id)
        self._cache[telegram_id] = (now + (self.TTL if avatar else self.MISS_TTL), avatar)
        self._cache.move_to_end(telegram_id)
        while len(self._cache) > self.MAX_ENTRIES:
            self._cache.popitem(last=False)
        return avatar
