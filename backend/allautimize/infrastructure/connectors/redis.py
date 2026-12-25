"""Provider for Redis connections."""

from typing import AsyncIterable

from dishka import Provider, Scope, provide
from redis.asyncio import ConnectionPool, Redis  # type: ignore[import-untyped]

from allautimize.core.settings import settings

__all__ = ["RedisConnectorProvider"]


class RedisConnectorProvider(Provider):
    """Provider for Redis connections."""

    @provide(scope=Scope.APP)
    async def provide_redis_pool(self) -> AsyncIterable[ConnectionPool]:
        """Provide Redis connection pool."""
        pool = ConnectionPool.from_url(
            url=settings.REDIS.DSN,
        )
        try:
            yield pool
        finally:
            await pool.disconnect()

    @provide(scope=Scope.REQUEST)
    async def provide_redis_session(self, pool: ConnectionPool) -> AsyncIterable[Redis]:
        """Provide Redis session - аналог Redis connection."""
        redis_client = Redis(connection_pool=pool)
        try:
            yield redis_client
        finally:
            await redis_client.close()
