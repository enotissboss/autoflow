"""Rows of the ``execution_waits`` table: runs paused by a waiting block (Р7)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = ["Wait", "CreateWaitCommand"]


class Wait(BaseModel):
    """A paused run waits for an event of a bot or for its deadline."""

    id: UUID
    execution_id: UUID
    node_id: str
    block_type: str
    block_version: int
    #: Any: settings of the node after templates, shape is defined by the block.
    settings: dict[str, Any]
    #: str: source of the event (``TriggerKind`` value).
    kind: str
    #: UUID | None: bot of a Telegram wait, explorer key of a poll (``None`` — none).
    credential_id: UUID | None
    owner_id: UUID
    deadline: datetime
    #: datetime: When the run started to wait (a poll looks for transfers since then).
    created_at: datetime
    #: int | None: a poll is checked every so many seconds.
    check_every_s: int | None = None
    #: int: Reminders still to send («Если нет ответа — напомнить»).
    reminders_left: int = 0
    #: Any: answers collected so far (``WaitBlock.collects_answers``), shape is the block's.
    progress: dict[str, Any] | None = None


class CreateWaitCommand(BaseModel):
    """Pause a run at a node."""

    execution_id: UUID
    node_id: str
    block_type: str
    block_version: int
    #: Any: settings of the node after templates.
    settings: dict[str, Any]
    kind: str
    credential_id: UUID | None
    owner_id: UUID
    deadline: datetime
    #: datetime | None: first check of a poll (``None`` — a wait for an event).
    next_check_at: datetime | None = None
    check_every_s: int | None = None
    #: int: Reminders of a wait for an event: the first at ``next_check_at``, then every
    #: ``check_every_s``.
    reminders_left: int = 0
