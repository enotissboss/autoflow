"""Commands about automations: API → every executor instance (exchange ``autoflow.control``)."""

from enum import StrEnum
from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = ["ControlEvent", "ControlMessage"]


class ControlEvent(StrEnum):
    """What happened to an automation."""

    ACTIVATED = "automation.activated"
    DEACTIVATED = "automation.deactivated"


class ControlMessage(BaseModel):
    """An automation was switched on (or switched to a new version) or off.

    The executor rebuilds its index of triggers; the database stays the source of truth
    (the reconcile fixes a lost message, stage 8).

    Attributes:
        event: What happened.
        automation_id: Automation.
        owner_id: Owner of the automation.
        version: For ``activated`` — the version that runs now.
        request_id: Id of the API request, for logs.
    """

    event: ControlEvent
    automation_id: UUID
    owner_id: UUID
    version: int | None = None
    request_id: str | None = None
