"""Lock shared by the executor instances (Redis): a bot is polled by one instance only,
the scheduler ticks on one instance (the leader).
"""

import secrets

from redis.asyncio import Redis  # type: ignore[import-untyped]

__all__ = ["RedisLock"]

# Продлить и снять блокировку можно только своим токеном: чужую (перехваченную после
# истечения срока) не трогаем.
_EXTEND = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('pexpire', KEYS[1], ARGV[2])
end
return 0
"""
_RELEASE = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


class RedisLock:
    """Lock with a lifetime: ``SET NX PX`` + extend and release by the owner token (Lua)."""

    _PREFIX = "lock:"

    def __init__(self, redis: Redis) -> None:
        """Init.

        Args:
            redis: Redis client.
        """
        self._redis = redis

    async def acquire(self, key: str, ttl_ms: int) -> str | None:
        """Take the lock.

        Args:
            key: What is locked, e.g. ``executor:scheduler:leader``.
            ttl_ms: Lifetime; the owner extends it while working.

        Returns:
            Token of the owner, or ``None`` if somebody else holds the lock.
        """
        token = secrets.token_hex(16)
        taken = await self._redis.set(self._PREFIX + key, token, nx=True, px=ttl_ms)
        return token if taken else None

    async def extend(self, key: str, token: str, ttl_ms: int) -> bool:
        """Extend own lock.

        Returns:
            ``False`` if the lock expired and was taken by somebody else.
        """
        result = await self._redis.eval(  # type: ignore[misc]
            _EXTEND, 1, self._PREFIX + key, token, ttl_ms
        )
        return bool(result)

    async def held(self, key: str) -> bool:
        """Whether somebody holds the lock now."""
        return bool(await self._redis.exists(self._PREFIX + key))

    async def release(self, key: str, token: str) -> None:
        """Release own lock; a lock of somebody else stays."""
        await self._redis.eval(_RELEASE, 1, self._PREFIX + key, token)  # type: ignore[misc]
