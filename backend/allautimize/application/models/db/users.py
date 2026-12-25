"""Rows of the ``users`` table."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = [
    "UserRole",
    "UserStatus",
    "User",
    "AdminUserRow",
    "CreateUserCommand",
    "ADMIN_ROLES",
    "is_admin",
    "sees_all",
]


class UserRole(StrEnum):
    """Role of a user."""

    USER = "user"
    ADMIN = "admin"
    #: Главный владелец сервиса: назначает администраторов (ровно один).
    SUPERADMIN = "superadmin"


#: frozenset[str]: Роли администраторов сервиса.
ADMIN_ROLES = frozenset({UserRole.ADMIN, UserRole.SUPERADMIN})


class UserStatus(StrEnum):
    """Access status: a new user waits for an admin decision."""

    PENDING = "pending"
    ACTIVE = "active"
    BLOCKED = "blocked"


class User(BaseModel):
    """Row of ``users``."""

    id: UUID
    telegram_id: int
    username: str | None
    name: str
    role: UserRole
    status: UserStatus
    created_at: datetime
    last_login_at: datetime | None
    decided_at: datetime | None
    decided_by: UUID | None
    #: bool: ему предложено главное владение (ждёт его согласия).
    superadmin_offer: bool = False
    #: bool: режим администратора включён в этой сессии (не столбец: из Redis).
    admin_mode: bool = False


def is_admin(user: User) -> bool:
    """Администратор или главный владелец (режим может быть выключен)."""
    return user.role in ADMIN_ROLES


def sees_all(user: User) -> bool:
    """Администратор во включённом режиме: видит и правит всё (ТЗ «удобство», п. 2)."""
    return is_admin(user) and user.admin_mode


class AdminUserRow(User):
    """User for the admin page: with the admin name and the number of automations."""

    decided_by_name: str | None
    automations_count: int


class CreateUserCommand(BaseModel):
    """Create a user on the first login."""

    telegram_id: int
    username: str | None
    name: str
    role: UserRole = UserRole.USER
    status: UserStatus = UserStatus.PENDING
