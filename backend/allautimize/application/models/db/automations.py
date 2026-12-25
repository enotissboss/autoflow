"""Rows of the ``automations`` and ``automation_versions`` tables."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = [
    "Graph",
    "AutomationStatus",
    "Automation",
    "ActiveAutomation",
    "AutomationVersion",
    "AutomationVersionDetail",
    "CreateAutomationCommand",
]

#: JSON of a schema graph ``{schema_version, nodes, edges}``. Its structure is checked
#: by the blocks layer (stage 4), the database stores it as is.
Graph = dict[str, Any]


class AutomationStatus(StrEnum):
    """Whether the automation is switched on."""

    INACTIVE = "inactive"
    ACTIVE = "active"


class Automation(BaseModel):
    """Row of ``automations`` (not deleted)."""

    id: UUID
    owner_id: UUID
    #: UUID | None: group of a shared automation; ``None`` — personal.
    group_id: UUID | None = None
    name: str
    description: str
    status: AutomationStatus
    draft_graph: Graph
    draft_revision: int
    draft_updated_at: datetime
    active_version: int | None
    latest_version: int | None
    published_revision: int | None
    #: str | None: Why the trigger does not work (Р6), written by the executor.
    trigger_error: str | None = None
    trigger_error_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    #: UUID | None: whose credentials run it: the owner of the group, or the owner himself.
    secrets_owner_id: UUID | None = None
    #: str | None: who changed it last / who switched it on (names).
    updated_by_name: str | None = None
    activated_by_name: str | None = None
    #: str | None: name of the owner (a person) and of the group of a shared automation.
    owner_name: str | None = None
    group_name: str | None = None
    #: str | None: role of the user who asked (``owner``/``editor``/``viewer``), set by the service.
    my_role: str | None = None

    @property
    def has_unpublished_changes(self) -> bool:
        """The draft differs from the latest published version."""
        if self.latest_version is None:
            return self.draft_revision > 0
        return self.published_revision != self.draft_revision


class ActiveAutomation(BaseModel):
    """Switched-on automation for the executor reconcile."""

    id: UUID
    owner_id: UUID
    active_version: int
    #: Graph: Graph of the active version.
    graph: Graph


class AutomationVersion(BaseModel):
    """Row of ``automation_versions`` without the graph, with the author name."""

    automation_id: UUID
    version: int
    created_at: datetime
    created_by: UUID
    created_by_name: str
    is_active: bool


class AutomationVersionDetail(AutomationVersion):
    """Published version with its graph."""

    graph: Graph


class CreateAutomationCommand(BaseModel):
    """Create an automation with an empty draft."""

    owner_id: UUID
    name: str
    description: str = ""
    #: UUID | None: group of a shared automation; ``None`` — personal.
    group_id: UUID | None = None
