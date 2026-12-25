"""System repositories provider."""

from dishka import Provider, Scope, provide

from allautimize.application.repositories.system.health import HealthRepository

__all__ = ["SystemRepositoryProvider"]

#: float: Timeout of one health check, seconds.
HEALTH_CHECK_TIMEOUT = 2.0


class SystemRepositoryProvider(Provider):
    """System repositories provider."""

    @provide(scope=Scope.APP)
    def get_health_repository(self) -> HealthRepository:
        """Provide health checks. Holds no connections, so one per process."""
        return HealthRepository(timeout=HEALTH_CHECK_TIMEOUT)
