"""Daily limit of AI requests of a user (Р13), shared by the executor instances."""

from datetime import UTC, datetime
from uuid import UUID

from redis.asyncio import Redis  # type: ignore[import-untyped]

__all__ = ["AiQuota"]


class AiQuota:
    """Counter of AI requests of a user per UTC day: ``ai:quota:<user>:<YYYYMMDD>``."""

    _PREFIX = "ai:quota:"
    #: int: Life of a counter, seconds: the day and a margin.
    _TTL = 2 * 24 * 3600

    def __init__(self, redis: Redis) -> None:
        """Init.

        Args:
            redis: Redis client.
        """
        self._redis = redis

    async def take(self, user_id: UUID, limit: int) -> bool:
        """Count one request if the user has requests left today.

        Returns:
            ``False`` — the limit of the day is used up (the request is not counted).
        """
        key = f"{self._PREFIX}{user_id}:{datetime.now(UTC):%Y%m%d}"
        used = int(await self._redis.incr(key))
        if used == 1:
            await self._redis.expire(key, self._TTL)
        if used > limit:
            await self._redis.decr(key)
            return False
        return True

    async def give_back(self, user_id: UUID) -> None:
        """Return a request that did not happen (the AI failed before answering)."""
        key = f"{self._PREFIX}{user_id}:{datetime.now(UTC):%Y%m%d}"
        if int(await self._redis.decr(key)) < 0:
            await self._redis.set(key, 0, ex=self._TTL)
