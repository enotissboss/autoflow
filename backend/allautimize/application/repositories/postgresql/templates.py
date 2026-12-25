"""Repository of ``shared_templates``: шаблоны по ссылке (снимок схемы без подключений)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)
from allautimize.core.models.base import BaseModel
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = ["SharedTemplate", "TemplateRepository"]


class SharedTemplate(BaseModel):
    """Действующая ссылка на шаблон.

    Attributes:
        graph: Снимок черновика без id подключений.
        author_name: Кто поделился (имя для страницы шаблона).
    """

    token: str
    automation_id: UUID
    name: str
    description: str
    graph: dict[str, Any]
    copies: int
    author_name: str = ""
    created_at: datetime
    updated_at: datetime


_COLUMNS = """
    t.token, t.automation_id, t.name, t.description, t.graph, t.copies,
    coalesce(u.name, '') AS author_name, t.created_at, t.updated_at
"""


class TemplateRepository(BaseRepository):
    """Ссылки «Поделиться шаблоном»: одна действующая на автоматизацию."""

    @handle_exception
    async def share(self, automation_id: UUID, user_id: UUID, token: str) -> SharedTemplate:
        """Создать ссылку или обновить снимок действующей (ссылка та же).

        Raises:
            EmptyResult: Автоматизации нет.
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                f"""
                WITH snap AS (
                    INSERT INTO shared_templates AS t
                        (token, automation_id, created_by, name, description, graph)
                    SELECT $3, a.id, $2, a.name, a.description,
                           archive_strip_credentials(a.draft_graph)
                    FROM automations a WHERE a.id = $1 AND a.deleted_at IS NULL
                    ON CONFLICT (automation_id) WHERE revoked_at IS NULL DO UPDATE
                    SET graph = EXCLUDED.graph, name = EXCLUDED.name,
                        description = EXCLUDED.description, created_by = EXCLUDED.created_by,
                        updated_at = now()
                    RETURNING t.*
                )
                SELECT {_COLUMNS} FROM snap t LEFT JOIN users u ON u.id = t.created_by
                """,
                automation_id,
                user_id,
                token,
            )
        if row is None:
            raise EmptyResult
        return SharedTemplate.model_validate(dict(row))

    @handle_exception
    async def for_automation(self, automation_id: UUID) -> SharedTemplate | None:
        """Действующая ссылка автоматизации, если есть."""
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                f"""
                SELECT {_COLUMNS} FROM shared_templates t LEFT JOIN users u ON u.id = t.created_by
                WHERE t.automation_id = $1 AND t.revoked_at IS NULL
                """,
                automation_id,
            )
        return SharedTemplate.model_validate(dict(row)) if row else None

    @handle_exception
    async def get(self, token: str) -> SharedTemplate:
        """Шаблон по ссылке.

        Raises:
            EmptyResult: Нет такой ссылки, она отключена или автоматизация удалена.
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                f"""
                SELECT {_COLUMNS}
                FROM shared_templates t
                JOIN automations a ON a.id = t.automation_id AND a.deleted_at IS NULL
                LEFT JOIN users u ON u.id = t.created_by
                WHERE t.token = $1 AND t.revoked_at IS NULL
                """,
                token,
            )
        if row is None:
            raise EmptyResult
        return SharedTemplate.model_validate(dict(row))

    @handle_exception
    async def revoke(self, automation_id: UUID) -> None:
        """Отключить ссылку: по ней больше не открыть шаблон."""
        async with self.session_factory() as conn:
            await conn.execute(
                "UPDATE shared_templates SET revoked_at = now() "
                "WHERE automation_id = $1 AND revoked_at IS NULL",
                automation_id,
            )

    @handle_exception
    async def count_copy(self, token: str) -> None:
        """По ссылке создали копию."""
        async with self.session_factory() as conn:
            await conn.execute(
                "UPDATE shared_templates SET copies = copies + 1 WHERE token = $1", token
            )
