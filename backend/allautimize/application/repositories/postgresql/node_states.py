"""Repository of the ``node_state`` table: state of a node between runs. Writer — executor."""

from typing import Any
from uuid import UUID

from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)

__all__ = ["NodeStateRepository"]


class NodeStateRepository(BaseRepository):
    """State of nodes of automations between runs: cursors of «only new since the last run»."""

    @handle_exception
    async def get(self, automation_id: UUID, node_id: str) -> dict[str, Any] | None:
        """State of a node, or ``None`` before its first saved run."""
        query = "SELECT state FROM node_state WHERE automation_id = $1 AND node_id = $2"
        async with self.session_factory() as conn:
            state: dict[str, Any] | None = await conn.fetchval(query, automation_id, node_id)
        return state

    @handle_exception
    async def save(self, automation_id: UUID, states: dict[str, dict[str, Any]]) -> None:
        """Save states of nodes of a run in one transaction.

        Args:
            automation_id: Automation of the run.
            states: Node id → its new state.
        """
        query = """
            INSERT INTO node_state (automation_id, node_id, state) VALUES ($1, $2, $3)
            ON CONFLICT (automation_id, node_id)
            DO UPDATE SET state = EXCLUDED.state, updated_at = now()
        """
        async with self.session_factory() as conn, conn.transaction():
            for node_id, state in states.items():
                await conn.execute(query, automation_id, node_id, state)
