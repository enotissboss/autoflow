"""Repository of the ``schema_archive`` and ``audit_log`` tables."""

from uuid import UUID

from allautimize.application.models.db.archive import (
    AddAuditCommand,
    ArchivedSchema,
    ArchivedSchemaDetail,
    AuditEntry,
)
from allautimize.application.repositories.postgresql.automations import _like_pattern
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = ["ArchiveRepository", "AuditRepository"]

_COLUMNS = """
    s.id, s.source_automation_id, s.name, s.description, s.owner_id, s.owner_name,
    s.group_name, s.reason, s.deleted_by_name, s.created_at, s.deleted_at
"""


class ArchiveRepository(BaseRepository):
    """Schemas of deleted automations (only admins see them)."""

    @handle_exception
    async def list_page(
        self, search: str | None, limit: int, offset: int
    ) -> tuple[list[ArchivedSchema], int]:
        """Recently deleted first; ``search`` — in the name, the owner or the group."""
        where = """
            $1::text IS NULL OR s.name ILIKE $1 ESCAPE '\\' OR s.owner_name ILIKE $1 ESCAPE '\\'
            OR s.group_name ILIKE $1 ESCAPE '\\'
        """
        pattern = _like_pattern(search) if search else None
        async with self.session_factory() as conn:
            rows = await conn.fetch(
                f"""SELECT {_COLUMNS} FROM schema_archive s WHERE {where}
                    ORDER BY s.deleted_at DESC, s.id LIMIT $2 OFFSET $3""",
                pattern,
                limit,
                offset,
            )
            total = await conn.fetchval(
                f"SELECT count(*) FROM schema_archive s WHERE {where}", pattern
            )
        return [ArchivedSchema.model_validate(dict(row)) for row in rows], total

    @handle_exception
    async def get(self, archive_id: UUID) -> ArchivedSchemaDetail:
        """A record with its schema.

        Raises:
            EmptyResult: No such record.
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                f"SELECT {_COLUMNS}, s.graph, s.credentials FROM schema_archive s WHERE s.id = $1",
                archive_id,
            )
        if row is None:
            raise EmptyResult
        return ArchivedSchemaDetail.model_validate(dict(row))

    @handle_exception
    async def remove(self, archive_id: UUID) -> None:
        """Delete a record for good.

        Raises:
            EmptyResult: No such record.
        """
        async with self.session_factory() as conn:
            result = await conn.execute("DELETE FROM schema_archive WHERE id = $1", archive_id)
        if result == "DELETE 0":
            raise EmptyResult


class AuditRepository(BaseRepository):
    """Journal of actions: who joined, published, deleted… Values of secrets are never here."""

    @handle_exception
    async def add(self, cmd: AddAuditCommand) -> None:
        """Write an action; the actor name is taken from ``users`` now (it may change later)."""
        query = """
            INSERT INTO audit_log (actor_id, actor_name, group_id, action, object_type, object_id,
                                   details)
            VALUES ($1, coalesce((SELECT name FROM users WHERE id = $1), ''), $2, $3, $4, $5,
                    $6::jsonb)
        """
        async with self.session_factory() as conn:
            await conn.execute(
                query,
                cmd.actor_id,
                cmd.group_id,
                cmd.action,
                cmd.object_type,
                cmd.object_id,
                cmd.details,
            )

    @handle_exception
    async def recent_exists(
        self, actor_id: UUID, object_id: str, action_prefix: str, minutes: int
    ) -> bool:
        """Было ли такое действие этого человека с объектом за последние ``minutes`` минут."""
        query = """
            SELECT true FROM audit_log
            WHERE actor_id = $1 AND object_id = $2 AND action LIKE $3 || '%'
              AND created_at > now() - make_interval(mins => $4)
            LIMIT 1
        """
        async with self.session_factory() as conn:
            found = await conn.fetchval(query, actor_id, object_id, action_prefix, minutes)
        return bool(found)

    @handle_exception
    async def list_page(
        self, group_id: UUID | None, limit: int, offset: int
    ) -> tuple[list[AuditEntry], int]:
        """Newest first; ``group_id`` — only this group (``None`` — everything, for an admin)."""
        where = "$1::uuid IS NULL OR l.group_id = $1"
        async with self.session_factory() as conn:
            rows = await conn.fetch(
                f"""SELECT l.id, l.created_at, l.actor_id, l.actor_name, l.group_id, l.action,
                           l.object_type, l.object_id, l.details
                    FROM audit_log l WHERE {where}
                    ORDER BY l.created_at DESC, l.id DESC LIMIT $2 OFFSET $3""",
                group_id,
                limit,
                offset,
            )
            total = await conn.fetchval(f"SELECT count(*) FROM audit_log l WHERE {where}", group_id)
        return [AuditEntry.model_validate(dict(row)) for row in rows], total
