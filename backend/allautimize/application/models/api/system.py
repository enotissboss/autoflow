"""System API models: health and the system check of the administrator."""

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from allautimize.core.models.base import BaseModel

__all__ = [
    "HealthStatus",
    "HealthComponents",
    "Health",
    "Liveness",
    "SystemCheck",
    "SystemCheckItem",
]


class HealthStatus(StrEnum):
    """State of the API or one of its connections (contract schema ``HealthStatus``)."""

    OK = "ok"
    UNAVAILABLE = "unavailable"


class HealthComponents(BaseModel):
    """State of each connection (contract schema ``HealthComponents``)."""

    postgres: HealthStatus
    redis: HealthStatus
    rabbitmq: HealthStatus


class Health(BaseModel):
    """Health response (contract schema ``Health``).

    Attributes:
        status: ``ok`` if all connections are available, otherwise ``unavailable``.
        components: State of each connection.
    """

    status: HealthStatus
    components: HealthComponents


class Liveness(BaseModel):
    """Liveness response (contract schema ``Liveness``): connections are not checked."""

    status: HealthStatus


class SystemCheckItem(BaseModel):
    """Contract schema ``SystemCheckItem``."""

    key: str = Field(
        description="postgres, redis, rabbitmq, executor, triggers, stuck_runs, failed_runs"
    )
    title: str
    ok: bool
    message: str
    details: list[str] = Field(default_factory=list)


class SystemCheck(BaseModel):
    """Contract schema ``SystemCheck``: ``ok`` — every check passed."""

    checked_at: datetime
    ok: bool
    checks: list[SystemCheckItem]
