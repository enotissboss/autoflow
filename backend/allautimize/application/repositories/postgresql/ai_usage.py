"""Repository of the ``ai_usage`` table. The writer is the executor, the API reads it."""

from datetime import datetime
from uuid import UUID

from allautimize.application.models.db.ai_usage import AddAiUsageCommand, AutomationAiUsage
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)

__all__ = ["AiUsageRepository"]


class AiUsageRepository(BaseRepository):
    """Spending of OpenRouter keys by automations."""

    @handle_exception
    async def add(self, cmd: AddAiUsageCommand) -> None:
        """Save one answer of a model."""
        async with self.session_factory() as conn:
            await conn.execute(
                """
                INSERT INTO ai_usage
                    (owner_id, credential_id, automation_id, execution_id, node_id, model,
                     tokens, cost, is_test)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                """,
                cmd.owner_id,
                cmd.credential_id,
                cmd.automation_id,
                cmd.execution_id,
                cmd.node_id,
                cmd.model,
                cmd.tokens,
                cmd.cost,
                cmd.is_test,
            )

    @handle_exception
    async def by_automation(
        self, owner_id: UUID, credential_id: UUID, since: datetime
    ) -> list[AutomationAiUsage]:
        """Spending of a credential of the owner since a moment, per automation, biggest first."""
        async with self.session_factory() as conn:
            rows = await conn.fetch(
                """
                SELECT u.automation_id,
                       coalesce(a.name, '') AS automation_name,
                       count(*)::integer AS requests,
                       coalesce(sum(u.tokens), 0)::integer AS tokens,
                       coalesce(sum(u.cost), 0)::float8 AS cost
                FROM ai_usage u
                LEFT JOIN automations a ON a.id = u.automation_id AND a.deleted_at IS NULL
                WHERE u.owner_id = $1 AND u.credential_id = $2 AND u.created_at >= $3
                GROUP BY u.automation_id, a.name
                ORDER BY cost DESC, requests DESC
                """,
                owner_id,
                credential_id,
                since,
            )
        return [AutomationAiUsage.model_validate(dict(row)) for row in rows]
