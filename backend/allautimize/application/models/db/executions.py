"""Rows of the ``executions`` and ``execution_steps`` tables."""

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from allautimize.application.models.db.automations import Graph
from allautimize.core.models.base import BaseModel

__all__ = [
    "ExecutionStatus",
    "StepStatus",
    "Execution",
    "ExecutionSummary",
    "ExecutionDetail",
    "ExecutionStep",
    "LastExecution",
    "CreateExecutionCommand",
    "SaveStepCommand",
]


class ExecutionStatus(StrEnum):
    """Status of a run. ``WAITING`` — paused by a waiting block (Р7), see ``execution_waits``."""

    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    SUCCESS = "success"
    FAILED = "failed"


class StepStatus(StrEnum):
    """Status of one step. ``WAITING`` — a waiting block waits for its event."""

    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    WAITING = "waiting"


class Execution(BaseModel):
    """Row of ``executions``."""

    id: UUID
    automation_id: UUID
    version: int | None
    draft_graph: Graph | None
    status: ExecutionStatus
    is_test: bool
    #: Any: data of the trigger, its shape is defined by the trigger block.
    trigger_payload: dict[str, Any]
    #: str | None: node of the trigger that started the run; ``None`` — the first trigger.
    trigger_node_id: str | None = None
    #: UUID | None: who started it (a test run); ``None`` — the trigger.
    started_by: UUID | None = None
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None


class ExecutionSummary(BaseModel):
    """Run for the history list: with the automation name, without the payload."""

    id: UUID
    automation_id: UUID
    automation_name: str
    version: int | None
    status: ExecutionStatus
    is_test: bool
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    error: str | None
    #: str | None: who started a test run (name); ``None`` — started by the trigger.
    started_by_name: str | None = None


class ExecutionStep(BaseModel):
    """Row of ``execution_steps``."""

    execution_id: UUID
    node_id: str
    block_type: str
    status: StepStatus
    port: str | None
    #: Any: settings of the block after templates, shape is defined by the block.
    input: dict[str, Any] | None
    #: Any: output of the block, shape is defined by the block.
    output: dict[str, Any] | None
    error: str | None
    attempts: int
    started_at: datetime
    duration_ms: int


class ExecutionDetail(ExecutionSummary):
    """Run with the trigger payload and the steps."""

    #: Any: data of the trigger, its shape is defined by the trigger block.
    trigger_payload: dict[str, Any]
    #: str | None: node of the trigger that started the run; ``None`` — the first trigger.
    trigger_node_id: str | None = None
    #: UUID | None: who started it (a test run); ``None`` — the trigger.
    started_by: UUID | None = None
    steps: list[ExecutionStep]


class LastExecution(BaseModel):
    """Last run of an automation, for the automations list."""

    automation_id: UUID
    id: UUID
    status: ExecutionStatus
    started_at: datetime


class CreateExecutionCommand(BaseModel):
    """Queue a run: of a version, or of a draft snapshot (test run)."""

    automation_id: UUID
    version: int | None
    draft_graph: Graph | None = None
    is_test: bool = False
    #: Any: data of the trigger, its shape is defined by the trigger block.
    trigger_payload: dict[str, Any]
    #: UUID | None: who started it (a test run); ``None`` — the trigger.
    started_by: UUID | None = None
    #: str | None: node of the trigger that starts the run (several triggers); ``None`` — the first.
    trigger_node_id: str | None = None


class SaveStepCommand(BaseModel):
    """Save the result of one node. Repeated for the same node it overwrites the step."""

    execution_id: UUID
    node_id: str
    block_type: str
    status: StepStatus
    port: str | None = None
    #: Any: settings of the block after templates, shape is defined by the block.
    input: dict[str, Any] | None = None
    #: Any: output of the block, shape is defined by the block.
    output: dict[str, Any] | None = None
    error: str | None = None
    attempts: int = 1
    started_at: datetime
    duration_ms: int
    #: Any: what the history keeps when the run is finished: ``input`` (settings before
    #: templates), ``output`` (summary of the output), ``trigger`` (the step of the trigger).
    #: ``None`` — a test run, it keeps everything.
    summary: dict[str, Any] | None = None
