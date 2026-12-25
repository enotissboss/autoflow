"""Health service: state of the API connections."""

import asyncio

from allautimize.application.models.api.system import Health, HealthComponents, HealthStatus
from allautimize.application.repositories.system.health import HealthRepository

__all__ = ["HealthService"]


class HealthService:
    """Collects the state of Postgres, Redis and RabbitMQ."""

    def __init__(self, checks: HealthRepository) -> None:
        """Init service.

        Args:
            checks: Availability checks of the connections.
        """
        self._checks = checks

    async def get_health(self) -> Health:
        """Run all checks at once.

        Returns:
            ``ok`` if every connection is available, otherwise ``unavailable``.
        """
        postgres, redis, rabbitmq = await asyncio.gather(
            self._checks.check_postgres(),
            self._checks.check_redis(),
            self._checks.check_rabbitmq(),
        )
        components = HealthComponents(
            postgres=self._status(postgres),
            redis=self._status(redis),
            rabbitmq=self._status(rabbitmq),
        )
        return Health(
            status=self._status(postgres and redis and rabbitmq),
            components=components,
        )

    @staticmethod
    def _status(available: bool) -> HealthStatus:
        """Convert a check result to ``HealthStatus``."""
        return HealthStatus.OK if available else HealthStatus.UNAVAILABLE
