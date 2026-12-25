"""Group API models (contract schemas ``Group*``, ``Invite*``)."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from allautimize.application.models.db import groups as db
from allautimize.core.models.base import BaseModel

__all__ = [
    "Group",
    "GroupList",
    "GroupDetail",
    "GroupMember",
    "GroupCreate",
    "GroupUpdate",
    "GroupDelete",
    "MemberRoleUpdate",
    "GroupInvite",
    "GroupInviteCreate",
    "GroupInviteCreated",
    "InvitePreview",
    "OwnerOffer",
    "CredentialRequest",
    "AuditEntry",
    "AuditPage",
]

GroupRole = Literal["owner", "editor", "viewer"]
GroupName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
GroupDescription = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class Group(BaseModel):
    """Contract schema ``Group``."""

    id: UUID
    name: str
    description: str
    owner_id: UUID
    owner_name: str
    owner_blocked: bool = Field(
        default=False, description="Владельца заблокировали — администратор назначает нового"
    )
    pending_owner_id: UUID | None = Field(description="Кому предложена передача владения")
    notify_publish: bool = Field(description="Сообщать владельцу о каждой публикации")
    members_count: int
    my_role: GroupRole = Field(
        description="Роль текущего пользователя (в режиме админа вне группы — editor)"
    )
    is_member: bool = Field(
        default=True, description="false — видна только в режиме администратора"
    )
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_row(cls, row: db.Group) -> "Group":
        """Build from a row (a role is set: the user is in the group or an admin)."""
        return cls.model_validate(
            {
                **row.model_dump(),
                "my_role": row.my_role or "viewer",
                "owner_blocked": row.owner_status == "blocked",
            }
        )


class GroupList(BaseModel):
    """Contract schema ``GroupList``."""

    items: list[Group]


class GroupMember(BaseModel):
    """Contract schema ``GroupMember``."""

    user_id: UUID
    name: str
    username: str | None
    role: GroupRole
    joined_at: datetime


class GroupDetail(Group):
    """Contract schema ``GroupDetail``: the group with its members."""

    members: list[GroupMember]


class GroupCreate(BaseModel):
    """Contract schema ``GroupCreate``."""

    name: GroupName
    description: GroupDescription = ""


class GroupUpdate(BaseModel):
    """Contract schema ``GroupUpdate``."""

    name: GroupName | None = None
    description: GroupDescription | None = None
    notify_publish: bool | None = None


class GroupDelete(BaseModel):
    """Contract schema ``GroupDelete``: the name typed for confirmation."""

    name: str = Field(max_length=100)


class MemberRoleUpdate(BaseModel):
    """Contract schema ``MemberRoleUpdate``."""

    role: Literal["editor", "viewer"]


class GroupInvite(BaseModel):
    """Contract schema ``GroupInvite``."""

    id: UUID
    role: GroupRole
    max_uses: int
    uses: int
    expires_at: datetime
    created_at: datetime


class GroupInviteCreate(BaseModel):
    """Contract schema ``GroupInviteCreate``."""

    role: Literal["editor", "viewer"]
    max_uses: int = Field(default=1, ge=1, le=20, description="Сколько человек может вступить")


class GroupInviteCreated(GroupInvite):
    """Contract schema ``GroupInviteCreated``: the token is shown once."""

    token: str = Field(description="Ссылка: <сайт>/invite/<token>. Больше не показывается")


class InvitePreview(BaseModel):
    """Contract schema ``InvitePreview``."""

    group_id: UUID
    group_name: str
    owner_name: str
    role: GroupRole
    valid: bool = Field(description="false — отозвана, истекла или исчерпана")


class CredentialRequest(BaseModel):
    """Contract schema ``CredentialRequest``: ask the owner to add a credential."""

    type: str = Field(max_length=50, description="Тип подключения")
    comment: str = Field(default="", max_length=300, description="Что нужно (например, какой бот)")


class AuditEntry(BaseModel):
    """Contract schema ``AuditEntry``: one action of the journal (без значений секретов)."""

    id: int
    created_at: datetime
    actor_name: str
    action: str
    object_type: str
    object_id: str
    details: dict[str, Any]


class AuditPage(BaseModel):
    """Contract schema ``AuditPage``."""

    items: list[AuditEntry]
    total: int
    limit: int
    offset: int


class OwnerOffer(BaseModel):
    """Contract schema ``OwnerOffer``."""

    user_id: UUID | None = Field(description="Кому предложить; null — отменить предложение")
