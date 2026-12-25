"""Rows of the ``groups``, ``group_members`` and ``group_invites`` tables."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = [
    "GroupRole",
    "Group",
    "GroupMember",
    "GroupInvite",
    "InvitePreview",
    "MAX_MEMBERS",
    "MAX_GROUPS",
]

#: int: Most members of a group.
MAX_MEMBERS = 20
#: int: Most groups one person is in.
MAX_GROUPS = 5


class GroupRole(StrEnum):
    """Role in a group (and on a personal automation its owner is ``owner``)."""

    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


class Group(BaseModel):
    """Row of ``groups`` with what the list shows."""

    id: UUID
    name: str
    description: str
    owner_id: UUID
    owner_name: str
    #: str: status of the owner: ``blocked`` — an admin has to appoint a new one.
    owner_status: str = "active"
    pending_owner_id: UUID | None
    notify_publish: bool
    members_count: int
    #: GroupRole | None: role of the user who asked; ``None`` — not a member (an admin).
    my_role: GroupRole | None = None
    #: bool: пользователь состоит в группе (False — режим администратора).
    is_member: bool = True
    created_at: datetime
    updated_at: datetime


class GroupMember(BaseModel):
    """A member of a group."""

    user_id: UUID
    name: str
    username: str | None
    telegram_id: int
    role: GroupRole
    joined_at: datetime


class GroupInvite(BaseModel):
    """An invite link (without the token: only its hash is stored)."""

    id: UUID
    group_id: UUID
    role: GroupRole
    max_uses: int
    uses: int
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime


class InvitePreview(BaseModel):
    """What the invited person sees before joining."""

    group_id: UUID
    group_name: str
    owner_name: str
    role: GroupRole
    #: bool: the link still works (not revoked, not expired, not used up).
    valid: bool
