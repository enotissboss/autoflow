"""Repository of the ``automations`` and ``automation_versions`` tables."""

from typing import Any
from uuid import UUID

import asyncpg

from allautimize.application.models.db.automations import (
    ActiveAutomation,
    Automation,
    AutomationStatus,
    AutomationVersion,
    AutomationVersionDetail,
    CreateAutomationCommand,
    Graph,
)
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)
from allautimize.core.models.exceptions.base import ConflictError
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = [
    "AutomationRepository",
    "DraftConflictError",
    "ActiveAutomationMoveError",
    "remap_credentials",
]

_AUTOMATION_COLUMNS = """
    a.id, a.owner_id, a.group_id, a.name, a.description, a.status,
    a.draft_graph, a.draft_revision, a.draft_updated_at,
    a.active_version, a.latest_version, a.published_revision,
    a.trigger_error, a.trigger_error_at,
    a.created_at, a.updated_at,
    coalesce((SELECT g.owner_id FROM groups g WHERE g.id = a.group_id), a.owner_id)
        AS secrets_owner_id,
    (SELECT u.name FROM users u WHERE u.id = a.updated_by) AS updated_by_name,
    (SELECT u.name FROM users u WHERE u.id = a.activated_by) AS activated_by_name,
    (SELECT u.name FROM users u WHERE u.id = a.owner_id) AS owner_name,
    (SELECT g.name FROM groups g WHERE g.id = a.group_id) AS group_name
"""

#: str: The automation is visible to user ``{user}``: own personal, or of a group the user is in.
_SEES = """(
    (a.group_id IS NULL AND a.owner_id = {user})
    OR a.group_id IN (SELECT m.group_id FROM group_members m WHERE m.user_id = {user})
)"""

#: str: Condition "the automation exists, is not deleted and is visible to the user".
#: ``$2`` is the user; ``NULL`` means an admin, who sees everything. What the user may do
#: with it (role) is checked by ``AccessService``.
_VISIBLE = f"a.id = $1 AND a.deleted_at IS NULL AND ($2::uuid IS NULL OR {_SEES.format(user='$2')})"

#: str: Switched-on automations with the graphs of their active versions (for the executor).
_ACTIVE_QUERY = """
    SELECT a.id, coalesce(g.owner_id, a.owner_id) AS owner_id, a.active_version, v.graph
    FROM automations a
    LEFT JOIN groups g ON g.id = a.group_id
    JOIN automation_versions v ON v.automation_id = a.id AND v.version = a.active_version
    WHERE a.status = 'active' AND a.deleted_at IS NULL AND a.active_version IS NOT NULL
"""

_VERSION_COLUMNS = """
    v.automation_id, v.version, v.created_at, v.created_by,
    author.name AS created_by_name,
    (a.active_version IS NOT DISTINCT FROM v.version) AS is_active
"""


class DraftConflictError(ConflictError):
    """The draft was saved from another tab: its revision is not the expected one."""

    message = "Схема была изменена в другой вкладке. Обновите страницу."


def remap_credentials(graph: Graph, mapping: dict[str, str | None]) -> Graph:
    """Graph with credential ids replaced by ``mapping``; an id mapped to ``None`` is removed."""
    nodes = []
    for node in graph.get("nodes") or []:
        settings = node.get("settings")
        if isinstance(settings, dict):
            new: dict[str, Any] = {}
            for key, value in settings.items():
                if isinstance(value, str) and value in mapping:
                    if mapping[value] is not None:
                        new[key] = mapping[value]
                else:
                    new[key] = value
            node = {**node, "settings": new}
        nodes.append(node)
    return {**graph, "nodes": nodes}


class ActiveAutomationMoveError(ConflictError):
    """A switched-on automation cannot move."""

    message = "Автоматизация включена — сначала выключите её."


class ActiveAutomationDeleteError(ConflictError):
    """An active automation cannot be deleted."""

    message = "Автоматизация включена — сначала выключите её."


def _like_pattern(search: str) -> str:
    """Pattern for ``ILIKE ... ESCAPE``: ``%`` and ``_`` in the search are plain characters."""
    escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class AutomationRepository(BaseRepository):
    """Automations, their drafts and published versions.

    Every method that takes ``owner_id`` sees only automations visible to this user (own
    personal and of the user's groups); ``owner_id=None`` is an admin, who sees all.
    """

    async def _without_deleted_credentials(self, conn: asyncpg.Connection, graph: Graph) -> Graph:
        """Keep stale editors from restoring references to credentials already deleted."""
        rows = await conn.fetch(
            """SELECT c.id FROM credentials c WHERE c.deleted_at IS NOT NULL
               AND jsonb_path_exists($1::jsonb, '$.nodes[*].settings.* ? (@ == $id)',
                                     jsonb_build_object('id', c.id::text))""",
            graph,
        )
        return remap_credentials(graph, {str(row["id"]): None for row in rows}) if rows else graph

    @handle_exception
    async def create(self, cmd: CreateAutomationCommand) -> Automation:
        """Create an automation with an empty draft.

        Raises:
            ForeignKeyViolation: No such owner.
        """
        query = f"""
            INSERT INTO automations AS a (owner_id, name, description, group_id)
            VALUES ($1, $2, $3, $4)
            RETURNING {_AUTOMATION_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, cmd.owner_id, cmd.name, cmd.description, cmd.group_id)
        return Automation.model_validate(dict(row))

    @handle_exception
    async def get(self, automation_id: UUID, owner_id: UUID | None) -> Automation:
        """Get an automation.

        Raises:
            EmptyResult: No such automation, it is deleted or belongs to another user.
        """
        query = f"SELECT {_AUTOMATION_COLUMNS} FROM automations a WHERE {_VISIBLE}"
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, automation_id, owner_id)
        if row is None:
            raise EmptyResult
        return Automation.model_validate(dict(row))

    @handle_exception
    async def list_page(
        self,
        owner_id: UUID | None,
        group_id: UUID | None,
        status: AutomationStatus | None,
        search: str | None,
        limit: int,
        offset: int,
        owner_kind: str | None = None,
    ) -> tuple[list[Automation], int]:
        """Automations, recently changed first.

        Args:
            owner_id: The user (``None`` — an admin: everything of the space).
            group_id: Space: the group, or ``None`` — personal automations.
            status: Only with this status (``None`` — any).
            search: Substring of the name, case-insensitive (``None`` — no filter).
            limit: Page size.
            offset: Rows to skip.
            owner_kind: Режим админа без группы: ``person`` — только личные, ``group`` — только
                групповые, ``None`` — все автоматизации сервиса.

        Returns:
            Page of automations and the total number of matching automations.
        """
        where = f"""
            a.deleted_at IS NULL
            AND (CASE WHEN $4::uuid IS NULL
                      THEN (CASE WHEN $1::uuid IS NULL
                                 THEN $5::text IS NULL
                                      OR ($5 = 'person' AND a.group_id IS NULL)
                                      OR ($5 = 'group' AND a.group_id IS NOT NULL)
                                 ELSE a.group_id IS NULL AND a.owner_id = $1 END)
                      ELSE a.group_id = $4 AND ($1::uuid IS NULL OR {_SEES.format(user='$1')}) END)
            AND ($2::text IS NULL OR a.status = $2)
            AND ($3::text IS NULL OR a.name ILIKE $3 ESCAPE '\\')
        """
        query = f"""
            SELECT {_AUTOMATION_COLUMNS}
            FROM automations a
            WHERE {where}
            ORDER BY a.updated_at DESC, a.id
            LIMIT $6 OFFSET $7
        """
        count_query = f"SELECT count(*) FROM automations a WHERE {where}"
        pattern = _like_pattern(search) if search is not None else None
        async with self.session_factory() as conn:
            args = (owner_id, status, pattern, group_id, owner_kind)
            rows = await conn.fetch(query, *args, limit, offset)
            total: int = await conn.fetchval(count_query, *args)
        return [Automation.model_validate(dict(row)) for row in rows], total

    @handle_exception
    async def update_info(
        self,
        automation_id: UUID,
        owner_id: UUID | None,
        name: str | None,
        description: str | None,
    ) -> Automation:
        """Change name and/or description. ``None`` keeps the field.

        Raises:
            EmptyResult: No such automation.
        """
        query = f"""
            UPDATE automations AS a
            SET name = coalesce($3, a.name),
                description = coalesce($4, a.description),
                updated_at = now()
            WHERE {_VISIBLE}
            RETURNING {_AUTOMATION_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, automation_id, owner_id, name, description)
        if row is None:
            raise EmptyResult
        return Automation.model_validate(dict(row))

    @handle_exception
    async def save_draft(
        self,
        automation_id: UUID,
        owner_id: UUID | None,
        graph: Graph,
        expected_revision: int,
    ) -> Automation:
        """Save the draft if nobody saved it since ``expected_revision``.

        Args:
            automation_id: Automation.
            owner_id: Owner (``None`` — admin).
            graph: New draft graph.
            expected_revision: Revision the client based its changes on.

        Returns:
            Automation with the new revision (``expected_revision + 1``).

        Raises:
            EmptyResult: No such automation.
            DraftConflictError: The draft was saved from somewhere else in between.
        """
        query = f"""
            UPDATE automations AS a
            SET draft_graph = $3,
                draft_revision = a.draft_revision + 1,
                draft_updated_at = now(),
                updated_at = now()
            WHERE {_VISIBLE} AND a.draft_revision = $4
            RETURNING {_AUTOMATION_COLUMNS}
        """
        async with self.session_factory() as conn:
            graph = await self._without_deleted_credentials(conn, graph)
            row = await conn.fetchrow(query, automation_id, owner_id, graph, expected_revision)
            if row is None:
                exists = await conn.fetchval(
                    f"SELECT true FROM automations a WHERE {_VISIBLE}", automation_id, owner_id
                )
                if exists:
                    raise DraftConflictError
                raise EmptyResult
        return Automation.model_validate(dict(row))

    @handle_exception
    async def publish(
        self,
        automation_id: UUID,
        owner_id: UUID | None,
        created_by: UUID,
        expected_revision: int,
    ) -> AutomationVersionDetail:
        """Publish the current draft as the next immutable version.

        Runs in a transaction with a row lock, so two publications get different numbers.

        Args:
            automation_id: Automation.
            owner_id: Owner (``None`` — admin).
            created_by: User who publishes.
            expected_revision: Revision of the draft that was checked before publishing.

        Returns:
            The new version.

        Raises:
            EmptyResult: No such automation.
            DraftConflictError: The draft changed after the check (saved from another tab).
        """
        async with self.session_factory() as conn, conn.transaction():
            row = await conn.fetchrow(
                f"""
                SELECT a.draft_graph, a.draft_revision, coalesce(a.latest_version, 0) + 1 AS next
                FROM automations a
                WHERE {_VISIBLE}
                FOR UPDATE
                """,
                automation_id,
                owner_id,
            )
            if row is None:
                raise EmptyResult
            if row["draft_revision"] != expected_revision:
                raise DraftConflictError
            await conn.execute(
                """
                INSERT INTO automation_versions (automation_id, version, graph, created_by)
                VALUES ($1, $2, $3, $4)
                """,
                automation_id,
                row["next"],
                row["draft_graph"],
                created_by,
            )
            await conn.execute(
                """
                UPDATE automations
                SET latest_version = $2, published_revision = $3, updated_at = now()
                WHERE id = $1
                """,
                automation_id,
                row["next"],
                row["draft_revision"],
            )
            return await self._get_version(conn, automation_id, row["next"])

    @handle_exception
    async def list_versions(
        self, automation_id: UUID, owner_id: UUID | None
    ) -> list[AutomationVersion]:
        """Published versions, newest first.

        Raises:
            EmptyResult: No such automation.
        """
        query = f"""
            SELECT {_VERSION_COLUMNS}
            FROM automations a
            JOIN automation_versions v ON v.automation_id = a.id
            JOIN users author ON author.id = v.created_by
            WHERE {_VISIBLE}
            ORDER BY v.version DESC
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, automation_id, owner_id)
            if not rows and not await conn.fetchval(
                f"SELECT true FROM automations a WHERE {_VISIBLE}", automation_id, owner_id
            ):
                raise EmptyResult
        return [AutomationVersion.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def get_version(
        self, automation_id: UUID, owner_id: UUID | None, version: int
    ) -> AutomationVersionDetail:
        """Get a published version with its graph.

        Raises:
            EmptyResult: No such automation or version.
        """
        async with self.session_factory() as conn:
            visible = await conn.fetchval(
                f"SELECT true FROM automations a WHERE {_VISIBLE}", automation_id, owner_id
            )
            if not visible:
                raise EmptyResult
            return await self._get_version(conn, automation_id, version)

    @handle_exception
    async def set_status(
        self,
        automation_id: UUID,
        owner_id: UUID | None,
        status: AutomationStatus,
        active_version: int | None,
    ) -> Automation:
        """Switch the automation on (with the version to run) or off.

        Args:
            automation_id: Automation.
            owner_id: Owner (``None`` — admin).
            status: New status.
            active_version: Version that runs; ``None`` when switching off.
                The caller checks that the version exists (``get_version``).

        Raises:
            EmptyResult: No such automation.
        """
        query = f"""
            UPDATE automations AS a
            SET status = $3, active_version = $4, updated_at = now()
            WHERE {_VISIBLE}
            RETURNING {_AUTOMATION_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, automation_id, owner_id, status, active_version)
        if row is None:
            raise EmptyResult
        return Automation.model_validate(dict(row))

    @handle_exception
    async def move_to_group(
        self, automation_id: UUID, group_id: UUID, mapping: dict[str, str | None]
    ) -> None:
        """Move a personal automation into a group with its history and versions.

        Credentials in the draft and in every version are replaced by ``mapping``.

        Raises:
            EmptyResult: No such automation.
            ActiveAutomationMoveError: It is switched on.
        """
        async with self.session_factory() as conn, conn.transaction():
            row = await conn.fetchrow(
                """SELECT status, draft_graph FROM automations
                   WHERE id = $1 AND deleted_at IS NULL FOR UPDATE""",
                automation_id,
            )
            if row is None:
                raise EmptyResult
            if row["status"] == AutomationStatus.ACTIVE:
                raise ActiveAutomationMoveError
            await conn.execute(
                """UPDATE automations SET group_id = $2, draft_graph = $3, updated_at = now()
                   WHERE id = $1""",
                automation_id,
                group_id,
                remap_credentials(row["draft_graph"], mapping),
            )
            versions = await conn.fetch(
                "SELECT version, graph FROM automation_versions WHERE automation_id = $1",
                automation_id,
            )
            for version in versions:
                await conn.execute(
                    """UPDATE automation_versions SET graph = $3
                       WHERE automation_id = $1 AND version = $2""",
                    automation_id,
                    version["version"],
                    remap_credentials(version["graph"], mapping),
                )

    @handle_exception
    async def copy_draft_without_credentials(self, source_id: UUID, target_id: UUID) -> None:
        """Copy the draft of one automation into another, without credentials."""
        query = """
            UPDATE automations t
            SET draft_graph = archive_strip_credentials(s.draft_graph),
                draft_revision = t.draft_revision + 1, draft_updated_at = now()
            FROM automations s
            WHERE t.id = $2 AND s.id = $1
        """
        async with self.session_factory() as conn:
            await conn.execute(query, source_id, target_id)

    @handle_exception
    async def save_collab_draft(self, automation_id: UUID, graph: Graph) -> None:
        """Write the draft from the joint editing (Yjs): the revision grows like on a save."""
        query = """
            UPDATE automations
            SET draft_graph = $2, draft_revision = draft_revision + 1,
                draft_updated_at = now(), updated_at = now()
            WHERE id = $1 AND deleted_at IS NULL AND draft_graph IS DISTINCT FROM $2::jsonb
        """
        async with self.session_factory() as conn, conn.transaction():
            # Serialize with credential deletion before reading deleted keys.
            await conn.fetchrow(
                "SELECT id FROM automations WHERE id = $1 FOR UPDATE", automation_id
            )
            graph = await self._without_deleted_credentials(conn, graph)
            await conn.execute(query, automation_id, graph)

    @handle_exception
    async def remember_opened(self, user_id: UUID, automation_id: UUID) -> None:
        """«Недавние»: пользователь открыл редактор автоматизации."""
        query = """
            INSERT INTO recent_automations (user_id, automation_id) VALUES ($1, $2)
            ON CONFLICT (user_id, automation_id) DO UPDATE SET opened_at = now()
        """
        async with self.session_factory() as conn:
            await conn.execute(query, user_id, automation_id)

    @handle_exception
    async def list_recent(
        self, user_id: UUID, group_id: UUID | None, limit: int = 5
    ) -> list[Automation]:
        """«Недавние» пространства: открытые этим пользователем, существующие и доступные ему.

        Visibility is the user's own (an admin too): another person's automation opened by an
        admin is not «recent» for him outside the admin mode.
        """
        query = f"""
            SELECT {_AUTOMATION_COLUMNS}
            FROM recent_automations r
            JOIN automations a ON a.id = r.automation_id
            WHERE r.user_id = $1 AND a.deleted_at IS NULL
              AND a.group_id IS NOT DISTINCT FROM $2::uuid
              AND {_SEES.format(user='$1')}
            ORDER BY r.opened_at DESC
            LIMIT $3
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, user_id, group_id, limit)
        return [Automation.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def mark_author(
        self, automation_id: UUID, user_id: UUID, activated: bool = False
    ) -> None:
        """Remember who changed the automation last (and who switched it on)."""
        query = """
            UPDATE automations
            SET updated_by = $2, activated_by = CASE WHEN $3 THEN $2 ELSE activated_by END
            WHERE id = $1
        """
        async with self.session_factory() as conn:
            await conn.execute(query, automation_id, user_id, activated)

    @handle_exception
    async def delete_to_archive(
        self, automation_id: UUID, owner_id: UUID | None, deleted_by: UUID
    ) -> UUID:
        """Delete a switched-off automation for good; its last draft goes to the archive.

        Versions, runs with steps, waits, values and AI spending are deleted. The row is
        locked first: switching on in parallel cannot leave a deleted automation running.

        Returns:
            Id of the archive record.

        Raises:
            EmptyResult: No such automation.
            ActiveAutomationDeleteError: The automation is switched on.
        """
        async with self.session_factory() as conn, conn.transaction():
            status = await conn.fetchval(
                f"SELECT a.status FROM automations a WHERE {_VISIBLE} FOR UPDATE",
                automation_id,
                owner_id,
            )
            if status is None:
                raise EmptyResult
            if status == AutomationStatus.ACTIVE:
                raise ActiveAutomationDeleteError
            archive_id: UUID = await conn.fetchval(
                "SELECT archive_automation($1, 'automation', $2, NULL)", automation_id, deleted_by
            )
            await conn.execute("SELECT purge_automation($1)", automation_id)
        return archive_id

    @handle_exception
    async def deactivate_all_for_owner(self, owner_id: UUID) -> list[UUID]:
        """Switch off personal automations of a user and of the groups the user owns (blocked).

        Returns:
            Ids of the automations that were switched on.
        """
        query = """
            UPDATE automations
            SET status = 'inactive', active_version = NULL, updated_at = now()
            WHERE status = 'active' AND deleted_at IS NULL
              AND ((owner_id = $1 AND group_id IS NULL)
                   OR group_id IN (SELECT id FROM groups WHERE owner_id = $1))
            RETURNING id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, owner_id)
        return [row["id"] for row in rows]

    @handle_exception
    async def list_active(self) -> list[ActiveAutomation]:
        """All switched-on automations with the graphs of their versions, for the executor."""
        async with self.session_factory() as conn:
            rows = await conn.fetch(_ACTIVE_QUERY)
        return [ActiveAutomation.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def get_active(self, automation_id: UUID) -> ActiveAutomation | None:
        """The automation with the graph of its version if it is switched on, else ``None``."""
        async with self.session_factory() as conn:
            row = await conn.fetchrow(f"{_ACTIVE_QUERY} AND a.id = $1", automation_id)
        return ActiveAutomation.model_validate(dict(row)) if row is not None else None

    @handle_exception
    async def list_trigger_errors(self, limit: int) -> list[tuple[str, str]]:
        """Switched-on automations whose trigger does not work: name and why (Р6)."""
        query = """
            SELECT a.name, a.trigger_error FROM automations a
            WHERE a.status = 'active' AND a.deleted_at IS NULL AND a.trigger_error IS NOT NULL
            ORDER BY a.trigger_error_at DESC NULLS LAST
            LIMIT $1
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, limit)
        return [(row["name"], row["trigger_error"]) for row in rows]

    @handle_exception
    async def set_trigger_error(self, automation_ids: list[UUID], error: str | None) -> None:
        """Why the trigger does not work (Р6); ``None`` clears it. Written by the executor only.

        Only changed rows are touched, so a healthy poll does not rewrite the table each time.
        """
        query = """
            UPDATE automations
            SET trigger_error = $2,
                trigger_error_at = CASE WHEN $2::text IS NULL THEN NULL ELSE now() END
            WHERE id = ANY($1::uuid[]) AND trigger_error IS DISTINCT FROM $2::text
        """
        async with self.session_factory() as conn:
            await conn.execute(query, automation_ids, error)

    @staticmethod
    async def _get_version(
        conn: asyncpg.Connection, automation_id: UUID, version: int
    ) -> AutomationVersionDetail:
        """Read one version on an open connection."""
        row = await conn.fetchrow(
            f"""
            SELECT {_VERSION_COLUMNS}, v.graph
            FROM automation_versions v
            JOIN automations a ON a.id = v.automation_id
            JOIN users author ON author.id = v.created_by
            WHERE v.automation_id = $1 AND v.version = $2
            """,
            automation_id,
            version,
        )
        if row is None:
            raise EmptyResult
        return AutomationVersionDetail.model_validate(dict(row))
