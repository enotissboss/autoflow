"""Rows of the ``schema_archive`` and ``audit_log`` tables."""

from datetime import datetime
from typing import Any
from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = ["ArchivedSchema", "ArchivedSchemaDetail", "AuditEntry", "AddAuditCommand"]


class ArchivedSchema(BaseModel):
    """Record of the schema archive (list)."""

    id: UUID
    source_automation_id: UUID
    name: str
    description: str
    owner_id: UUID | None
    owner_name: str
    group_name: str | None
    #: str: automation / group / user / legacy — what was deleted.
    reason: str
    deleted_by_name: str
    created_at: datetime
    deleted_at: datetime


class ArchivedSchemaDetail(ArchivedSchema):
    """Record of the schema archive with the schema."""

    graph: dict[str, Any]
    #: list[dict]: ``{node_id, field, type, name}`` — credentials the blocks had.
    credentials: list[dict[str, Any]]


class AddAuditCommand(BaseModel):
    """One action for the journal; never values of secrets."""

    actor_id: UUID | None
    action: str
    object_type: str
    object_id: str
    group_id: UUID | None = None
    details: dict[str, Any] = {}


class AuditEntry(BaseModel):
    """Row of ``audit_log``."""

    id: int
    created_at: datetime
    actor_id: UUID | None
    actor_name: str
    group_id: UUID | None
    action: str
    object_type: str
    object_id: str
    details: dict[str, Any]
