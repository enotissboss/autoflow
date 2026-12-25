"""Availability checks of Postgres, Redis and RabbitMQ."""

import asyncio

import aio_pika
import asyncpg
from redis.asyncio import Redis  # type: ignore[import-untyped]

from allautimize.core.logger import get_logger
from allautimize.core.settings import settings

__all__ = ["HealthRepository"]

logger = get_logger(__name__)


class HealthRepository:
    """Checks that each connection is available.

    Every check opens its own short connection instead of taking the pools from DI:
    the pools and the broker are created on first use and fail to be created when
    the service is down, which would break the whole health request instead of
    showing which connection is unavailable.
    """

    def __init__(self, timeout: float) -> None:
        """Init repository.

        Args:
            timeout: Timeout of one check, seconds.
        """
        self._timeout = timeout

    async def check_postgres(self) -> bool:
        """Run ``SELECT 1`` in Postgres.

        Returns:
            ``True`` if Postgres answered in time.
        """
        try:
            connection = await asyncpg.connect(dsn=settings.POSTGRES.DSN, timeout=self._timeout)
            try:
                await connection.fetchval("SELECT 1", timeout=self._timeout)
            finally:
                await connection.close(timeout=self._timeout)
        except Exception as exc:  # boundary of the check: any failure means unavailable
            logger.warning("Postgres is unavailable.", extra={"context": {"error": repr(exc)}})
            return False
        return True

    async def check_redis(self) -> bool:
        """Send ``PING`` to Redis.

        Returns:
            ``True`` if Redis answered in time.
        """
        client = Redis.from_url(
            settings.REDIS.DSN,
            socket_connect_timeout=self._timeout,
            socket_timeout=self._timeout,
        )
        try:
            await asyncio.wait_for(client.ping(), timeout=self._timeout)
        except Exception as exc:  # boundary of the check: any failure means unavailable
            logger.warning("Redis is unavailable.", extra={"context": {"error": repr(exc)}})
            return False
        finally:
            await client.aclose()
        return True

    async def runs_consumers(self, queue: str) -> int | None:
        """Number of consumers of a queue: executor instances listening to the runs.

        Returns:
            The number, or ``None`` if RabbitMQ or the queue is unavailable.
        """
        try:
            connection = await aio_pika.connect(settings.RABBITMQ.DSN, timeout=self._timeout)
            try:
                channel = await connection.channel()
                declared = await channel.declare_queue(queue, passive=True)
                count = declared.declaration_result.consumer_count
            finally:
                await connection.close()
        except Exception as exc:  # boundary of the check: any failure means unknown
            logger.warning("Runs queue is unavailable.", extra={"context": {"error": repr(exc)}})
            return None
        return int(count or 0)

    async def check_rabbitmq(self) -> bool:
        """Connect to RabbitMQ and ping it.

        Returns:
            ``True`` if RabbitMQ answered in time.
        """
        # A plain (not robust) connection: the FastStream broker reconnects forever
        # in the background after a failed connect, even after ``stop()``.
        try:
            connection = await aio_pika.connect(settings.RABBITMQ.DSN, timeout=self._timeout)
            await connection.close()
        except Exception as exc:  # boundary of the check: any failure means unavailable
            logger.warning("RabbitMQ is unavailable.", extra={"context": {"error": repr(exc)}})
            return False
        return True
