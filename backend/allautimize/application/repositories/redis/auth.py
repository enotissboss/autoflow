"""Redis storage of login tokens and sessions of the site."""

import hashlib
from uuid import UUID

from redis.asyncio import Redis  # type: ignore[import-untyped]

from allautimize.application.models.db.auth import LoginToken, LoginTokenStatus

__all__ = ["LoginTokenRepository", "SessionRepository"]


class LoginTokenRepository:
    """One-time login tokens: ``auth:login:<token>`` → :class:`.LoginToken` (JSON), with TTL."""

    _PREFIX = "auth:login:"

    def __init__(self, redis: Redis) -> None:
        """Init repository.

        Args:
            redis: Redis client of the request.
        """
        self._redis = redis

    async def create(self, token: str, nonce: str, ttl: int) -> None:
        """Store a new waiting token.

        Args:
            token: Random token from the bot link.
            nonce: Value of the browser ``login_nonce`` cookie.
            ttl: Lifetime, seconds.
        """
        record = LoginToken(nonce=nonce)
        await self._redis.set(self._PREFIX + token, record.model_dump_json(), ex=ttl, nx=True)

    async def get(self, token: str) -> LoginToken | None:
        """Get a token.

        Returns:
            Token, or ``None`` if it expired or was used.
        """
        raw = await self._redis.get(self._PREFIX + token)
        return None if raw is None else LoginToken.model_validate_json(raw)

    async def confirm(self, token: str, user_id: UUID) -> bool:
        """Mark the token confirmed by the user, keeping its TTL.

        Returns:
            ``False`` if the token expired in between.
        """
        record = await self.get(token)
        if record is None:
            return False
        record.status = LoginTokenStatus.CONFIRMED
        record.user_id = user_id
        saved = await self._redis.set(
            self._PREFIX + token, record.model_dump_json(), keepttl=True, xx=True
        )
        return bool(saved)

    async def delete(self, token: str) -> bool:
        """Delete a token (it is one-time).

        Returns:
            ``True`` if this call deleted it: two parallel polls cannot both use it.
        """
        return bool(await self._redis.delete(self._PREFIX + token))


class SessionRepository:
    """Sessions of the site.

    ``auth:session:<sha256(token)>`` → user id, with TTL; ``auth:user_sessions:<user_id>`` —
    set of session hashes of the user, to end all of them at once. The token itself is
    not stored: a leaked Redis dump does not give working sessions.
    """

    _SESSION_PREFIX = "auth:session:"
    _USER_PREFIX = "auth:user_sessions:"
    _ADMIN_PREFIX = "auth:admin_mode:"
    #: int: Режим администратора выключается сам через 8 часов.
    ADMIN_MODE_TTL = 8 * 3600

    def __init__(self, redis: Redis) -> None:
        """Init repository.

        Args:
            redis: Redis client of the request.
        """
        self._redis = redis

    @staticmethod
    def _hash(token: str) -> str:
        """Hash of the session token: the key in Redis."""
        return hashlib.sha256(token.encode()).hexdigest()

    async def create(self, token: str, user_id: UUID, ttl: int) -> None:
        """Store a session.

        Args:
            token: Random session token from the cookie.
            user_id: Owner of the session.
            ttl: Lifetime, seconds.
        """
        token_hash = self._hash(token)
        user_key = f"{self._USER_PREFIX}{user_id}"
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.set(self._SESSION_PREFIX + token_hash, str(user_id), ex=ttl)
            pipe.sadd(user_key, token_hash)
            pipe.expire(user_key, ttl)
            await pipe.execute()

    async def get_user_id(self, token: str) -> UUID | None:
        """Get the owner of a session.

        Returns:
            User id, or ``None`` if there is no such session.
        """
        raw = await self._redis.get(self._SESSION_PREFIX + self._hash(token))
        return None if raw is None else UUID(raw.decode() if isinstance(raw, bytes) else raw)

    async def set_admin_mode(self, token: str, on: bool) -> None:
        """Режим администратора этой сессии (ТЗ «удобство», п. 2): 8 часов или до выхода."""
        key = self._ADMIN_PREFIX + self._hash(token)
        if on:
            await self._redis.set(key, "1", ex=self.ADMIN_MODE_TTL)
        else:
            await self._redis.delete(key)

    async def get_admin_mode(self, token: str) -> bool:
        """Включён ли режим администратора в этой сессии."""
        return bool(await self._redis.exists(self._ADMIN_PREFIX + self._hash(token)))

    async def delete(self, token: str) -> None:
        """End one session (logout)."""
        token_hash = self._hash(token)
        await self._redis.delete(self._ADMIN_PREFIX + token_hash)
        raw = await self._redis.getdel(self._SESSION_PREFIX + token_hash)
        if raw is not None:
            user_id = raw.decode() if isinstance(raw, bytes) else raw
            await self._redis.srem(f"{self._USER_PREFIX}{user_id}", token_hash)

    async def delete_all_for_user(self, user_id: UUID) -> int:
        """End all sessions of a user (block).

        Returns:
            How many sessions were ended.
        """
        user_key = f"{self._USER_PREFIX}{user_id}"
        hashes = await self._redis.smembers(user_key)
        plain = [h.decode() if isinstance(h, bytes) else h for h in hashes]
        keys = [self._SESSION_PREFIX + h for h in plain] + [self._ADMIN_PREFIX + h for h in plain]
        deleted = await self._redis.delete(*keys) if keys else 0
        await self._redis.delete(user_key)
        return int(deleted)
