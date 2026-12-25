"""Contract schemas ``TemplateLink``, ``TemplatePreview``, ``TemplateCopy`` (v0.20)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from allautimize.application.repositories.postgresql.templates import SharedTemplate
from allautimize.core.models.base import BaseModel

__all__ = ["TemplateLink", "TemplatePreview", "TemplateCopy"]


class TemplateLink(BaseModel):
    """Contract schema ``TemplateLink``: действующая ссылка «Поделиться шаблоном»."""

    token: str
    path: str = Field(description="Адрес страницы шаблона на сайте: /t/<token>")
    copies: int = Field(description="Сколько копий создали по ссылке")
    updated_at: datetime = Field(description="Когда сделан снимок схемы")

    @classmethod
    def from_row(cls, row: SharedTemplate) -> "TemplateLink":
        """Build from a row."""
        return cls(
            token=row.token, path=f"/t/{row.token}", copies=row.copies, updated_at=row.updated_at
        )


class TemplatePreview(BaseModel):
    """Contract schema ``TemplatePreview``: что откроет получатель ссылки."""

    token: str
    name: str
    description: str
    author_name: str = Field(description="Кто поделился")
    graph: dict[str, Any] = Field(description="Схема без подключений")
    needs: list[str] = Field(description="Типы подключений, которые понадобятся")
    updated_at: datetime


class TemplateCopy(BaseModel):
    """Contract schema ``TemplateCopy``."""

    group_id: UUID | None = Field(default=None, description="В эту группу; без него — в личное")
