"""Auth API models (contract schemas ``User``, ``TelegramLogin*``)."""

from typing import Literal
from uuid import UUID

from pydantic import Field

from allautimize.application.models.db import users as db
from allautimize.core.models.base import BaseModel

__all__ = [
    "AdminModeRequest",
    "UserRole",
    "UserStatus",
    "User",
    "TelegramLoginStart",
    "TelegramLoginPollRequest",
    "TelegramLoginPoll",
    "SessionStatus",
]

UserRole = db.UserRole
UserStatus = db.UserStatus


class AdminModeRequest(BaseModel):
    """Contract schema ``AdminModeRequest``."""

    on: bool


class User(BaseModel):
    """Contract schema ``User``."""

    id: UUID
    telegram_id: int = Field(description="ID пользователя в Telegram")
    username: str | None = Field(description="@username без @, может отсутствовать")
    name: str = Field(description="Имя и фамилия из Telegram")
    role: UserRole
    status: UserStatus
    admin_mode: bool = Field(
        default=False,
        description="Режим администратора включён в этой сессии (ТЗ «удобство», п. 2)",
    )
    superadmin_offer: bool = Field(
        default=False, description="Ему предложено главное владение — ждёт его согласия"
    )

    @classmethod
    def from_row(cls, row: db.User) -> "User":
        """Build from a ``users`` row."""
        return cls.model_validate(row.model_dump(include=set(cls.model_fields)))


class TelegramLoginStart(BaseModel):
    """Contract schema ``TelegramLoginStart``."""

    token: str = Field(description="Одноразовый токен входа — передавать в poll")
    bot_link: str = Field(description="Ссылка на бота входа — открыть в новой вкладке")
    expires_in: int = Field(description="Сколько секунд действует токен")


class TelegramLoginPollRequest(BaseModel):
    """Contract schema ``TelegramLoginPollRequest``."""

    token: str = Field(min_length=16, max_length=128)


class TelegramLoginPoll(BaseModel):
    """Contract schema ``TelegramLoginPoll``."""

    status: Literal["waiting", "confirmed", "expired"]
    user: User | None = Field(description="Заполнен только при status=confirmed")


class SessionStatus(BaseModel):
    """Contract schema ``SessionStatus``: вошёл ли человек (активный пользователь)."""

    signed_in: bool
