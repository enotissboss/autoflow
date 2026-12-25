"""PostgreSQL provider for dishka."""

import json
from collections.abc import AsyncIterable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Callable

import asyncpg
from dishka import Provider, Scope, provide

from allautimize.core.settings import settings

__all__ = ["PostgreSQLConnectorProvider", "init_connection"]


async def init_connection(connection: asyncpg.Connection) -> None:
    """Set up a new connection: ``json``/``jsonb`` are read and written as Python objects.

    Args:
        connection: New connection of the pool.
    """
    for type_name in ("json", "jsonb"):
        await connection.set_type_codec(
            type_name,
            encoder=json.dumps,
            decoder=json.loads,
            schema="pg_catalog",
        )


class PostgreSQLConnectorProvider(Provider):
    """Provider for PostgreSQL connections."""

    @provide(scope=Scope.APP)
    async def provide_postgresql_pool(self) -> AsyncIterable[asyncpg.pool.Pool]:
        """Provide PostgreSQL connection pool."""
        pool = await asyncpg.create_pool(
            dsn=settings.POSTGRES.DSN,
            min_size=settings.POSTGRES.MIN_CONNECTION,
            max_size=settings.POSTGRES.MAX_CONNECTION,
            init=init_connection,
        )
        try:
            yield pool
        finally:
            await pool.close()

    @provide(scope=Scope.REQUEST)
    async def provide_db_connection_factory(
        self, pool: asyncpg.pool.Pool
    ) -> Callable[[], AbstractAsyncContextManager[asyncpg.Connection]]:
        """Provide a database connection for the request."""

        @asynccontextmanager  # type: ignore
        async def get_connection_factory() -> AsyncIterable[asyncpg.Connection]:
            async with pool.acquire() as conn:
                yield conn

        return get_connection_factory  # noqa
