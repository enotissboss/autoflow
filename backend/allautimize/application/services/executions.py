"""Run history: what the user may see."""

from datetime import datetime
from uuid import UUID

from allautimize.application.models.db.executions import (
    ExecutionDetail,
    ExecutionStatus,
    ExecutionSummary,
)
from allautimize.application.models.db.users import User, sees_all
from allautimize.application.repositories.postgresql.executions import ExecutionRepository

__all__ = ["ExecutionService"]


class ExecutionService:
    """Runs of the user's automations; an admin sees the runs of everybody.

    Runs of deleted automations stay readable (history is kept 30 days — stage 10).
    """

    def __init__(self, executions: ExecutionRepository) -> None:
        """Init.

        Args:
            executions: Runs repository.
        """
        self._executions = executions

    async def list_page(
        self,
        user: User,
        automation_id: UUID | None,
        status: ExecutionStatus | None,
        started_from: datetime | None,
        started_to: datetime | None,
        limit: int,
        offset: int,
        group_id: UUID | None = None,
    ) -> tuple[list[ExecutionSummary], int]:
        """Runs, newest first, and the total number of matching runs.

        Without ``automation_id`` — runs of the space: the group, or personal (``group_id=None``).
        A run of an automation the user does not see is not in the list even with its id.
        """
        return await self._executions.list_page(
            self._owner_scope(user),
            automation_id,
            status,
            started_from,
            started_to,
            limit,
            offset,
            group_id,
        )

    async def get(self, user: User, execution_id: UUID) -> ExecutionDetail:
        """A run with its steps.

        Raises:
            EmptyResult: No such run, or it is of another user (404).
        """
        return await self._executions.get_detail(execution_id, self._owner_scope(user))

    @staticmethod
    def _owner_scope(user: User) -> UUID | None:
        """Owner filter of the repository: ``None`` — an admin sees all runs."""
        return None if sees_all(user) else user.id
