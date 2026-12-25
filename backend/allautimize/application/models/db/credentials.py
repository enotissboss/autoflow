"""Rows of the ``credentials`` table."""

from datetime import datetime
from uuid import UUID

from allautimize.application.models.db.automations import AutomationStatus
from allautimize.core.models.base import BaseModel

__all__ = ["Credential", "CredentialSecret", "CredentialUsage", "CreateCredentialCommand"]


class Credential(BaseModel):
    """Row of ``credentials`` without the secret, with the number of automations using it."""

    id: UUID
    owner_id: UUID
    #: UUID | None: credential of a group (owned by the owner of the group); ``None`` — personal.
    group_id: UUID | None = None
    type: str
    name: str
    created_at: datetime
    updated_at: datetime
    used_in_automations: int


class CredentialUsage(BaseModel):
    """Automation that uses a credential (draft or running version)."""

    automation_id: UUID
    name: str
    status: AutomationStatus


class CredentialSecret(BaseModel):
    """Encrypted secret of a credential. Only for the execution context, never for the API."""

    id: UUID
    owner_id: UUID
    type: str
    data_encrypted: bytes


class CreateCredentialCommand(BaseModel):
    """Create a credential. ``data_encrypted`` is already encrypted (``SecretBox``)."""

    owner_id: UUID
    type: str
    name: str
    data_encrypted: bytes
    #: str | None: SHA-256 of the bot token (Р2: one bot — one credential), else ``None``.
    secret_hash: str | None = None
    #: UUID | None: credential of this group; ``None`` — personal.
    group_id: UUID | None = None
