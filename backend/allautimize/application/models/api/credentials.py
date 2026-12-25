"""Credentials API models (contract schemas ``Credential*``). Secrets are never in responses."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from allautimize.application.models.db import credentials as db
from allautimize.application.models.db.automations import AutomationStatus
from allautimize.core.models.base import BaseModel

__all__ = [
    "CredentialType",
    "Credential",
    "CredentialCreate",
    "CredentialTestResult",
    "CredentialInfo",
    "CredentialUsage",
    "SheetCheckRequest",
    "SheetCheckResult",
    "TelegramAccountStart",
    "TelegramAccountCode",
    "TelegramAccountPassword",
    "TelegramAccountStep",
    "CredentialOptionsRequest",
    "CredentialOption",
    "CredentialOptions",
]


class CredentialType(BaseModel):
    """Contract schema ``CredentialType``."""

    type: str
    title: str
    description: str
    #: Any: JSON Schema, its shape is defined by the type.
    data_schema: dict[str, Any] = Field(description="JSON Schema формы секретных полей")
    login: bool = Field(
        default=False, description="Подключается входом по коду (Telegram-аккаунт), а не формой"
    )


class Credential(BaseModel):
    """Contract schema ``Credential``: without the secret."""

    id: UUID
    group_id: UUID | None = Field(
        description="Подключение группы (секрет у её владельца); null — личное"
    )
    type: str
    name: str
    created_at: datetime
    updated_at: datetime
    used_in_automations: int = Field(description="В скольких автоматизациях используется")

    @classmethod
    def from_row(cls, row: db.Credential) -> "Credential":
        """Build from a ``credentials`` row (it has no secret)."""
        return cls.model_validate(row.model_dump(include=set(cls.model_fields)))


class CredentialCreate(BaseModel):
    """Contract schema ``CredentialCreate``."""

    type: str
    name: str = Field(min_length=1, max_length=200)
    #: Any: secret fields by ``data_schema`` of the type, checked by the service.
    data: dict[str, Any] = Field(description="Секретные поля по data_schema типа")
    group_id: UUID | None = Field(
        default=None, description="Создать в группе (только владелец группы)"
    )


class CredentialTransfer(BaseModel):
    """Contract schema ``CredentialTransfer``: подарить подключение (без согласия получателя)."""

    group_id: UUID | None = Field(
        default=None, description="В эту группу (вы в ней владелец или редактор)"
    )
    username: str | None = Field(
        default=None, max_length=64, description="Или этому человеку по @username"
    )
    automation_ids: list[UUID] = Field(
        default_factory=list,
        description="Выключенные личные автоматизации с этим ключом — в группу вместе с ним",
    )


class CredentialTestResult(BaseModel):
    """Contract schema ``CredentialTestResult``."""

    ok: bool
    message: str = Field(description="Например: «Подключено: @sales_bot»")


class CredentialInfo(BaseModel):
    """Contract schema ``CredentialInfo``: live check and details of the type, no secret."""

    type: str
    checked_at: datetime = Field(description="Когда проверили (время ответа)")
    check_ok: bool
    check_message: str
    #: Any: fields of the type (bot, Google key, OpenRouter limit).
    details: dict[str, Any] = Field(description="Сведения типа")


class CredentialUsage(BaseModel):
    """Contract schema ``CredentialUsage``."""

    automation_id: UUID
    name: str
    status: AutomationStatus

    @classmethod
    def from_row(cls, row: db.CredentialUsage) -> "CredentialUsage":
        """Build from a row of the usages query."""
        return cls.model_validate(row.model_dump())


class SheetCheckRequest(BaseModel):
    """Contract schema ``SheetCheckRequest``."""

    spreadsheet: str = Field(
        min_length=1, max_length=500, description="Ссылка на таблицу или её ID"
    )


class SheetCheckResult(BaseModel):
    """Contract schema ``SheetCheckResult``."""

    ok: bool
    title: str | None = Field(default=None, description="Название таблицы, если доступ есть")
    message: str


class TelegramAccountStart(BaseModel):
    """Contract schema ``TelegramAccountStart``: начать вход в аккаунт Telegram (юзербот)."""

    name: str = Field(default="", max_length=200, description="Название; пусто — @username")
    api_id: int = Field(gt=0, description="api_id с my.telegram.org")
    api_hash: str = Field(min_length=1, max_length=64, description="api_hash с my.telegram.org")
    phone: str = Field(min_length=5, max_length=32, description="Номер аккаунта, +79991234567")
    group_id: UUID | None = Field(
        default=None, description="Подключить в группу (только владелец группы)"
    )


class TelegramAccountCode(BaseModel):
    """Contract schema ``TelegramAccountCode``: код из Telegram."""

    code: str = Field(min_length=3, max_length=10)


class TelegramAccountPassword(BaseModel):
    """Contract schema ``TelegramAccountPassword``: пароль двухэтапной проверки."""

    password: str = Field(min_length=1, max_length=256)


class TelegramAccountStep(BaseModel):
    """Contract schema ``TelegramAccountStep``: что нужно дальше."""

    login_id: str
    step: str = Field(description="code — ввести код; password — пароль 2FA; done — подключено")
    hint: str | None = Field(default=None, description="Подсказка к паролю 2FA")
    credential: Credential | None = Field(default=None, description="Подключение (step=done)")


class CredentialOptionsRequest(BaseModel):
    """Contract schema ``CredentialOptionsRequest``: какой список нужен полю блока."""

    kind: str = Field(min_length=1, max_length=64, description="Например bitrix24.stages")
    parent: str = Field(
        default="", max_length=200, description="Значение поля, от которого зависит список"
    )


class CredentialOption(BaseModel):
    """Contract schema ``CredentialOption``."""

    value: str
    label: str


class CredentialOptions(BaseModel):
    """Contract schema ``CredentialOptions``: список или текст, почему его нет."""

    options: list[CredentialOption] = Field(default_factory=list)
    error: str | None = None
