"""Admin API models: users and the schema archive."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import Field

from allautimize.application.models.api.auth import User
from allautimize.application.models.db.users import AdminUserRow
from allautimize.core.models.base import BaseModel

__all__ = [
    "AdminRoleUpdate",
    "SuperadminOffer",
    "AdminUser",
    "AdminUserPage",
    "ArchivedSchema",
    "ArchivedSchemaDetail",
    "ArchivedSchemaPage",
    "ArchiveRestoreResult",
]


class AdminUser(User):
    """Contract schema ``AdminUser``."""

    created_at: datetime = Field(description="Когда впервые вошёл (подал заявку)")
    last_login_at: datetime | None
    decided_at: datetime | None = Field(description="Когда администратор одобрил или заблокировал")
    decided_by: str | None = Field(description="Имя администратора, принявшего решение")
    automations_count: int

    @classmethod
    def from_admin_row(cls, row: AdminUserRow) -> "AdminUser":
        """Build from a row of the admin list (``decided_by`` is the admin name)."""
        data = row.model_dump()
        data["decided_by"] = row.decided_by_name
        return cls.model_validate(data)


class AdminUserPage(BaseModel):
    """Contract schema ``AdminUserPage``."""

    items: list[AdminUser]
    total: int
    limit: int
    offset: int


class AdminRoleUpdate(BaseModel):
    """Contract schema ``AdminRoleUpdate``: назначить или снять администратора."""

    admin: bool


class SuperadminOffer(BaseModel):
    """Contract schema ``SuperadminOffer``: кому предложить главное владение."""

    username: str = Field(min_length=1, max_length=64, description="@username администратора")


class ArchivedSchemaReason(StrEnum):
    """What was deleted: the automation, its group, its owner, or before the archive existed."""

    AUTOMATION = "automation"
    GROUP = "group"
    USER = "user"
    LEGACY = "legacy"


class ArchivedSchema(BaseModel):
    """Contract schema ``ArchivedSchema``."""

    id: UUID
    source_automation_id: UUID
    name: str
    description: str
    owner_id: UUID | None = Field(description="null — владельца больше нет")
    owner_name: str
    group_name: str | None = Field(description="Группа, где была автоматизация; null — личная")
    reason: ArchivedSchemaReason
    deleted_by_name: str = Field(description="Кто удалил; пусто — неизвестно")
    created_at: datetime
    deleted_at: datetime


class ArchivedCredential(BaseModel):
    """Contract schema ``ArchivedCredential``: what credential a block had."""

    node_id: str
    field: str
    type: str
    name: str


class ArchivedSchemaDetail(ArchivedSchema):
    """Contract schema ``ArchivedSchemaDetail``."""

    graph: dict[str, Any] = Field(description="Последний черновик без id подключений")
    credentials: list[ArchivedCredential]


class ArchivedSchemaPage(BaseModel):
    """Contract schema ``ArchivedSchemaPage``."""

    items: list[ArchivedSchema]
    total: int
    limit: int
    offset: int


class ArchiveRestoreResult(BaseModel):
    """Contract schema ``ArchiveRestoreResult``."""

    automation_id: UUID
