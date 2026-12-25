"""Run history API models (contract schemas ``Execution*``)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from allautimize.application.models.api.automations import ExecutionStatus
from allautimize.application.models.db import executions as db
from allautimize.core.models.base import BaseModel

__all__ = [
    "ExecutionStatus",
    "StepStatus",
    "ExecutionSummary",
    "ExecutionDetail",
    "ExecutionStep",
    "ExecutionPage",
]

StepStatus = db.StepStatus


def _api_status(status: db.ExecutionStatus) -> ExecutionStatus:
    """Status for the contract (the database may give it as a plain string)."""
    return ExecutionStatus(str(status))


class ExecutionSummary(BaseModel):
    """Contract schema ``ExecutionSummary``."""

    id: UUID
    automation_id: UUID
    automation_name: str
    version: int | None = Field(description="null — тестовый запуск черновика")
    status: ExecutionStatus
    is_test: bool
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    error: str | None = Field(description="Понятный текст ошибки для пользователя")
    started_by_name: str | None = Field(
        default=None, description="Кто запустил тест; null — запуск по триггеру"
    )

    @classmethod
    def from_row(cls, row: db.ExecutionSummary) -> "ExecutionSummary":
        """Build from a run of the history."""
        return cls.model_validate(
            {**row.model_dump(include=set(cls.model_fields)), "status": _api_status(row.status)}
        )


class ExecutionStep(BaseModel):
    """Contract schema ``ExecutionStep``."""

    node_id: str
    block_type: str
    status: StepStatus
    port: str | None = Field(description="По какому выходу пошли дальше")
    #: Any: settings of the block after templates (secrets are not included).
    input: dict[str, Any] | None
    #: Any: output of the block, shape is defined by the block.
    output: dict[str, Any] | None
    error: str | None
    attempts: int
    started_at: datetime
    duration_ms: int


class ExecutionDetail(ExecutionSummary):
    """Contract schema ``ExecutionDetail``: the run with the trigger data and the steps."""

    #: Any: data of the trigger, its shape is defined by the trigger block.
    trigger_payload: dict[str, Any]
    trigger_node_id: str | None = Field(
        default=None, description="Какой триггер начал запуск (их может быть несколько)"
    )
    steps: list[ExecutionStep]

    @classmethod
    def from_detail(cls, row: db.ExecutionDetail) -> "ExecutionDetail":
        """Build from a run with its steps (in the order they started)."""
        return cls.model_validate(
            {
                **ExecutionSummary.from_row(row).model_dump(),
                "trigger_payload": row.trigger_payload,
                "trigger_node_id": row.trigger_node_id,
                "steps": [
                    step.model_dump(include=set(ExecutionStep.model_fields)) for step in row.steps
                ],
            }
        )


class ExecutionPage(BaseModel):
    """Contract schema ``ExecutionPage``."""

    items: list[ExecutionSummary]
    total: int
    limit: int
    offset: int
