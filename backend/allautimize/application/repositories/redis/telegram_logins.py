"""Logins of Telegram accounts between their steps (Redis): ``tg:login:<id>``, 10 minutes.

The value is encrypted by the service (it holds the session of the login and api_hash): Redis
never sees them in the clear.
"""

from redis.asyncio import Redis  # type: ignore[import-untyped]

__all__ = ["TelegramLogins"]


class TelegramLogins:
    """Encrypted states of logins of Telegram accounts."""

    _KEY = "tg:login:"
    #: int: Life of a login: Telegram codes live about as long.
    TTL = 600

    def __init__(self, redis: Redis) -> None:
        """Init.

        Args:
            redis: Redis client.
        """
        self._redis = redis

    async def get(self, login_id: str) -> str | None:
        """Encrypted state of a login, ``None`` if it is over or unknown."""
        raw = await self._redis.get(self._KEY + login_id)
        if raw is None:
            return None
        return raw.decode() if isinstance(raw, bytes) else str(raw)

    async def set(self, login_id: str, state: str) -> None:
        """Save the state of a login for :attr:`TTL` seconds (from its first step)."""
        await self._redis.set(self._KEY + login_id, state, ex=self.TTL)

    async def update(self, login_id: str, state: str) -> None:
        """Change the state of a login, keeping its time left."""
        await self._redis.set(self._KEY + login_id, state, keepttl=True)

    async def delete(self, login_id: str) -> None:
        """Forget a login (finished or abandoned)."""
        await self._redis.delete(self._KEY + login_id)
