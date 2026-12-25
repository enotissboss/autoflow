"""Repository of the ``assistant_messages`` table (chat of «Помощь ИИ»)."""

from typing import Any
from uuid import UUID

from allautimize.application.models.db.assistant import AssistantMessage
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)

__all__ = ["AssistantRepository"]

_COLUMNS = "id, role, content, graph, attachments, cost::float8 AS cost, created_at"


class AssistantRepository(BaseRepository):
    """Chats of people with the AI about automations; a chat lives 30 days."""

    @handle_exception
    async def add(
        self,
        automation_id: UUID,
        user_id: UUID,
        role: str,
        content: str,
        graph: dict[str, Any] | None = None,
        attachments: list[str] | None = None,
        cost: float | None = None,
    ) -> AssistantMessage:
        """Save one message."""
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                f"""
                INSERT INTO assistant_messages
                    (automation_id, user_id, role, content, graph, attachments, cost)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                RETURNING {_COLUMNS}
                """,
                automation_id,
                user_id,
                role,
                content,
                graph,
                attachments or [],
                cost,
            )
        return AssistantMessage.model_validate(dict(row))

    @handle_exception
    async def history(
        self, automation_id: UUID, user_id: UUID, limit: int = 50
    ) -> list[AssistantMessage]:
        """Last messages of the chat, oldest first; messages older than 30 days are deleted."""
        async with self.session_factory() as conn:
            await conn.execute(
                "DELETE FROM assistant_messages WHERE created_at < now() - interval '30 days'"
            )
            rows = await conn.fetch(
                f"""
                SELECT * FROM (
                    SELECT {_COLUMNS} FROM assistant_messages
                    WHERE automation_id = $1 AND user_id = $2
                    ORDER BY id DESC LIMIT $3
                ) last ORDER BY id
                """,
                automation_id,
                user_id,
                limit,
            )
        return [AssistantMessage.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def clear(self, automation_id: UUID, user_id: UUID) -> None:
        """«Очистить чат»."""
        async with self.session_factory() as conn:
            await conn.execute(
                "DELETE FROM assistant_messages WHERE automation_id = $1 AND user_id = $2",
                automation_id,
                user_id,
            )
