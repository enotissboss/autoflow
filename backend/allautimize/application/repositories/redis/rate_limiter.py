"""Rate limits shared by all instances (Redis): API requests, Telegram sends, run starts."""

import asyncio
from time import monotonic

from redis.asyncio import Redis  # type: ignore[import-untyped]

__all__ = ["RateLimiter"]


class RateLimiter:
    """Fixed window counter: ``ratelimit:<key>`` lives ``window`` seconds."""

    _PREFIX = "ratelimit:"

    def __init__(self, redis: Redis) -> None:
        """Init limiter.

        Args:
            redis: Redis client of the request.
        """
        self._redis = redis

    async def hit(self, key: str, limit: int, window: int) -> int | None:
        """Count one action.

        Args:
            key: What is limited, e.g. ``auth:start:<ip>``.
            limit: How many actions are allowed in the window.
            window: Length of the window, seconds.

        Returns:
            ``None`` if the action is allowed, otherwise in how many seconds to retry.
        """
        redis_key = self._PREFIX + key
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(redis_key)
            pipe.expire(redis_key, window, nx=True)
            pipe.ttl(redis_key)
            count, _, ttl = await pipe.execute()
        if count <= limit:
            return None
        return max(int(ttl), 1)

    async def wait_for_slot(self, key: str, limit: int, window: int, max_wait: float) -> bool:
        """Count one action, waiting for the next window while the limit is used up.

        Args:
            key: What is limited, e.g. ``tg:chat:<bot>:<chat>``.
            limit: How many actions are allowed in the window.
            window: Length of the window, seconds.
            max_wait: Longest wait, seconds.

        Returns:
            ``False`` if no slot came in ``max_wait``.
        """
        deadline = monotonic() + max_wait
        while True:
            retry = await self.hit(key, limit, window)
            if retry is None:
                return True
            left = deadline - monotonic()
            if left <= 0:
                return False
            await asyncio.sleep(min(retry, left))

    async def known(self, key: str, member: str) -> bool:
        """Whether a member is in a remembered set (a dialog of an account, a flood mark)."""
        return bool(await self._redis.sismember(self._PREFIX + key, member))

    async def remember(self, key: str, member: str, ttl: int | None = None) -> None:
        """Add a member to a set; ``ttl`` — the set lives that many seconds."""
        redis_key = self._PREFIX + key
        await self._redis.sadd(redis_key, member)
        if ttl is not None:
            await self._redis.expire(redis_key, ttl)

    async def add_up_to(self, key: str, member: str, limit: int, ttl: int) -> bool:
        """Add a member to a set of at most ``limit`` members (atomically).

        Returns:
            ``True`` if the member is in the set now, ``False`` if the set is full.
        """
        script = """
            if redis.call('SISMEMBER', KEYS[1], ARGV[1]) == 1 then return 1 end
            if redis.call('SCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
            redis.call('SADD', KEYS[1], ARGV[1])
            redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3]))
            return 1
        """
        added = await self._redis.eval(script, 1, self._PREFIX + key, member, limit, ttl)
        return bool(added)
