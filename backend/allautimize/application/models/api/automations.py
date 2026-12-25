"""Automations API models (contract schemas ``Automation*``, ``Draft*``, ``TestRun*``)."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from allautimize.application.models.app.graph import Graph
from allautimize.application.models.db import automations as db
from allautimize.application.models.db import executions as db_executions
from allautimize.core.models.base import BaseModel

__all__ = [
    "AutomationStatus",
    "ExecutionStatus",
    "LastExecution",
    "Draft",
    "AutomationSummary",
    "Automation",
    "AutomationPage",
    "AutomationCreate",
    "AutomationUpdate",
    "DraftUpdate",
    "AutomationVersion",
    "AutomationVersionDetail",
    "TestRunRequest",
    "TestRunResponse",
]

AutomationStatus = db.AutomationStatus


class ExecutionStatus(StrEnum):
    """Contract schema ``ExecutionStatus``."""

    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    SUCCESS = "success"
    FAILED = "failed"


class LastExecution(BaseModel):
    """Contract schema ``LastExecution``."""

    id: UUID
    status: ExecutionStatus
    started_at: datetime

    @classmethod
    def from_row(cls, row: db_executions.LastExecution | None) -> "LastExecution | None":
        """Build from the last run of an automation."""
        if row is None:
            return None
        return cls(id=row.id, status=ExecutionStatus(str(row.status)), started_at=row.started_at)


class Draft(BaseModel):
    """Contract schema ``Draft``."""

    graph: Graph
    revision: int = Field(description="Передавать как base_revision при следующем сохранении")
    updated_at: datetime

    @classmethod
    def from_row(cls, row: db.Automation) -> "Draft":
        """Draft of an automation."""
        return cls(
            graph=Graph.model_validate(row.draft_graph),
            revision=row.draft_revision,
            updated_at=row.draft_updated_at,
        )


class AutomationSummary(BaseModel):
    """Contract schema ``AutomationSummary``."""

    id: UUID
    group_id: UUID | None = Field(description="Группа общей автоматизации; null — личная")
    my_role: Literal["owner", "editor", "viewer"] = Field(
        description="Что может пользователь: owner — всё, editor — править, viewer — смотреть"
    )
    name: str
    description: str
    status: AutomationStatus
    active_version: int | None = Field(description="Версия, которая работает сейчас")
    latest_version: int | None = Field(description="Последняя опубликованная версия")
    has_unpublished_changes: bool = Field(description="Черновик отличается от последней версии")
    trigger_error: str | None = Field(
        default=None, description="Почему триггер включённой автоматизации не работает"
    )
    trigger_error_at: datetime | None = Field(default=None, description="Когда это заметили")
    created_at: datetime
    updated_at: datetime
    owner_id: UUID | None = Field(default=None, description="Владелец (автор групповой)")
    owner_name: str = Field(default="", description="Чья: имя владельца (автора групповой)")
    group_name: str | None = Field(default=None, description="Имя группы общей автоматизации")
    updated_by_name: str | None = Field(default=None, description="Кто менял последним")
    activated_by_name: str | None = Field(default=None, description="Кто включил")
    last_execution: LastExecution | None

    @classmethod
    def from_row(
        cls, row: db.Automation, last: db_executions.LastExecution | None
    ) -> "AutomationSummary":
        """Build from a row and its last run."""
        return cls.model_validate(cls._fields_of(row, last))

    @classmethod
    def _fields_of(
        cls, row: db.Automation, last: db_executions.LastExecution | None
    ) -> dict[str, Any]:
        """Fields of the summary taken from the row."""
        return {
            **row.model_dump(include=set(AutomationSummary.model_fields) - {"last_execution"}),
            "has_unpublished_changes": row.has_unpublished_changes,
            "last_execution": LastExecution.from_row(last),
        }


class Automation(AutomationSummary):
    """Contract schema ``Automation``: the summary with the draft."""

    draft: Draft

    @classmethod
    def from_row(cls, row: db.Automation, last: db_executions.LastExecution | None) -> "Automation":
        """Build from a row and its last run."""
        return cls.model_validate({**cls._fields_of(row, last), "draft": Draft.from_row(row)})


class AutomationPage(BaseModel):
    """Contract schema ``AutomationPage``."""

    items: list[AutomationSummary]
    total: int
    limit: int
    offset: int


# Spaces around are stripped before the length checks: a name of only spaces is too short.
AutomationName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
AutomationDescription = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class AutomationCreate(BaseModel):
    """Contract schema ``AutomationCreate``."""

    name: AutomationName
    description: AutomationDescription = ""
    group_id: UUID | None = Field(
        default=None, description="Создать в группе (владелец или редактор)"
    )


class RecentAutomation(BaseModel):
    """Contract schema ``RecentAutomation``: строка «Недавних» в меню."""

    id: UUID
    name: str
    status: AutomationStatus
    group_id: UUID | None


class AutomationMove(BaseModel):
    """Contract schema ``AutomationMove``: move a personal automation into a group."""

    group_id: UUID
    credentials: dict[UUID, UUID | None] = Field(
        default_factory=dict,
        description="Личное подключение → подключение группы того же типа (null — убрать)",
    )


class AutomationUpdate(BaseModel):
    """Contract schema ``AutomationUpdate``: a missing field is kept."""

    name: AutomationName | None = None
    description: AutomationDescription | None = None


class DraftUpdate(BaseModel):
    """Contract schema ``DraftUpdate``."""

    graph: Graph
    base_revision: int = Field(ge=0)


class AutomationVersion(BaseModel):
    """Contract schema ``AutomationVersion``."""

    version: int
    created_at: datetime
    created_by: str = Field(description="Имя пользователя")
    is_active: bool = Field(description="Эта версия работает сейчас")

    @classmethod
    def from_row(cls, row: db.AutomationVersion) -> "AutomationVersion":
        """Build from a version row (``created_by`` is the author name)."""
        return cls(
            version=row.version,
            created_at=row.created_at,
            created_by=row.created_by_name,
            is_active=row.is_active,
        )


class AutomationVersionDetail(AutomationVersion):
    """Contract schema ``AutomationVersionDetail``."""

    graph: Graph

    @classmethod
    def from_detail(cls, row: db.AutomationVersionDetail) -> "AutomationVersionDetail":
        """Build from a version row with its graph."""
        return cls(
            **AutomationVersion.from_row(row).model_dump(),
            graph=Graph.model_validate(row.graph),
        )


class TestRunRequest(BaseModel):
    """Contract schema ``TestRunRequest``."""

    source: Literal["draft", "version"] = Field(
        description="Запускать черновик или опубликованную версию"
    )
    version: int | None = Field(default=None, ge=1, description="Обязателен при source=version")
    #: Any: data of the trigger by its ``output_schema``.
    trigger_payload: dict[str, Any] = Field(description="Тестовые данные триггера")
    trigger_node_id: str | None = Field(
        default=None,
        description="С какого триггера запустить (их несколько); по умолчанию — первый",
    )


class TestRunResponse(BaseModel):
    """Contract schema ``TestRunResponse``."""

    execution_id: UUID
