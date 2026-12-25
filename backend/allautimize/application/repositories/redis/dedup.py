"""Deduplication of trigger events across the executor instances (Redis)."""

from redis.asyncio import Redis  # type: ignore[import-untyped]

__all__ = ["Dedup"]


class Dedup:
    """«Was this event already handled?» across all instances (``SET NX EX``)."""

    _PREFIX = "dedup:"

    def __init__(self, redis: Redis) -> None:
        """Init.

        Args:
            redis: Redis client.
        """
        self._redis = redis

    async def first_time(self, key: str, ttl_s: int) -> bool:
        """Mark the event handled.

        Args:
            key: Event, e.g. ``schedule:<automation_id>:<moment>``.
            ttl_s: How long to remember it.

        Returns:
            ``True`` only for the first call with this key.
        """
        return bool(await self._redis.set(self._PREFIX + key, "1", nx=True, ex=ttl_s))

    async def forget(self, key: str) -> None:
        """Forget the event: the run was not created, the next attempt may start it."""
        await self._redis.delete(self._PREFIX + key)
