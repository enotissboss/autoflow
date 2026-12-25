"""Repository of the ``execution_waits`` table. The writer is the executor."""

from typing import Any
from uuid import UUID

from allautimize.application.models.db.waits import CreateWaitCommand, Wait
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)

__all__ = ["WaitRepository"]

_WAIT_COLUMNS = """
    w.id, w.execution_id, w.node_id, w.block_type, w.block_version, w.settings, w.kind,
    w.credential_id, w.owner_id, w.deadline, w.created_at, w.check_every_s, w.progress,
    w.reminders_left
"""

#: str: Waits for updates of Telegram (not polls of explorers, whose credential is a key).
_NOT_POLL = "w.kind <> 'poll'"


class WaitRepository(BaseRepository):
    """Paused runs and what they wait for (Р7).

    A wait is resolved once: :meth:`resolve` deletes the row, so of two instances (or of an
    event and the deadline at the same moment) only one goes on with the run.
    """

    @handle_exception
    async def pause(self, cmd: CreateWaitCommand) -> None:
        """Pause a running run at a node. Repeated for the same node it keeps the first wait."""
        async with self.session_factory() as conn, conn.transaction():
            await conn.execute(
                """
                INSERT INTO execution_waits
                    (execution_id, node_id, block_type, block_version, settings, kind,
                     credential_id, owner_id, deadline, next_check_at, check_every_s,
                     reminders_left)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                ON CONFLICT (execution_id, node_id) DO NOTHING
                """,
                cmd.execution_id,
                cmd.node_id,
                cmd.block_type,
                cmd.block_version,
                cmd.settings,
                cmd.kind,
                cmd.credential_id,
                cmd.owner_id,
                cmd.deadline,
                cmd.next_check_at,
                cmd.check_every_s,
                cmd.reminders_left,
            )
            await conn.execute(
                "UPDATE executions SET status = 'waiting' WHERE id = $1 AND status = 'running'",
                cmd.execution_id,
            )

    @handle_exception
    async def resolve(
        self, wait_id: UUID, port: str, output: dict[str, Any], summary: dict[str, Any]
    ) -> UUID | None:
        """Finish a wait: save the step of the node and queue the run again.

        Args:
            wait_id: Wait.
            port: Port the node goes on through (received, timeout…).
            output: Output of the node (JSON).
            summary: What the history keeps of the output after the run (``summary.output``
                of the step; a test run has no summary and keeps the output).

        Returns:
            Run to publish again, or ``None`` if the wait was already resolved.
        """
        async with self.session_factory() as conn, conn.transaction():
            row = await conn.fetchrow(
                "DELETE FROM execution_waits WHERE id = $1 RETURNING execution_id, node_id",
                wait_id,
            )
            if row is None:
                return None
            await conn.execute(
                """
                UPDATE execution_steps
                SET status = 'success', port = $3, output = $4,
                    summary = CASE WHEN summary IS NULL THEN NULL
                                   ELSE summary || jsonb_build_object('output', $5::jsonb) END,
                    duration_ms = (extract(epoch FROM now() - started_at) * 1000)::integer
                WHERE execution_id = $1 AND node_id = $2
                """,
                row["execution_id"],
                row["node_id"],
                port,
                output,
                summary,
            )
            await conn.execute(
                "UPDATE executions SET status = 'queued' WHERE id = $1 AND status = 'waiting'",
                row["execution_id"],
            )
        execution_id: UUID = row["execution_id"]
        return execution_id

    @handle_exception
    async def add_answer(self, wait_id: UUID, key: str, answer: Any) -> dict[str, Any] | None:
        """Keep an answer of a wait that collects several; one statement, so two at once lose
        nothing.

        Returns:
            All answers so far, or ``None``: the key has an answer already, or the wait is over.
        """
        query = """
            UPDATE execution_waits
            SET progress = coalesce(progress, '{}'::jsonb)
                || jsonb_build_object($2::text, $3::jsonb)
            WHERE id = $1 AND NOT coalesce(progress ? $2, false)
            RETURNING progress
        """
        async with self.session_factory() as conn:
            progress: dict[str, Any] | None = await conn.fetchval(query, wait_id, key, answer)
        return progress

    @handle_exception
    async def list_for_credential(self, credential_id: UUID) -> list[Wait]:
        """Waits for updates of a bot."""
        query = f"""
            SELECT {_WAIT_COLUMNS} FROM execution_waits w
            WHERE w.credential_id = $1 AND {_NOT_POLL}
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, credential_id)
        return [Wait.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def credentials(self) -> dict[UUID, UUID]:
        """Bots that have waits → the owner of the waits (a credential has one owner)."""
        query = f"""
            SELECT DISTINCT ON (w.credential_id) w.credential_id, w.owner_id
            FROM execution_waits w
            WHERE w.credential_id IS NOT NULL AND {_NOT_POLL}
        """  # pauses («Пауза») wait for no bot; polls wait for an explorer, not a bot
        async with self.session_factory() as conn:
            rows = await conn.fetch(query)
        return {row["credential_id"]: row["owner_id"] for row in rows}

    @handle_exception
    async def list_expired(self, limit: int) -> list[Wait]:
        """Waits whose deadline has passed, the oldest first."""
        query = f"""
            SELECT {_WAIT_COLUMNS} FROM execution_waits w
            WHERE w.deadline <= now()
            ORDER BY w.deadline
            LIMIT $1
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, limit)
        return [Wait.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def take_due_polls(self, limit: int) -> list[Wait]:
        """Polls whose check is due; their next check is moved at once (a lease).

        ``FOR UPDATE SKIP LOCKED``: two executor instances never check one poll at once.
        """
        query = f"""
            UPDATE execution_waits w
            SET next_check_at = now() + make_interval(secs => w.check_every_s)
            WHERE w.id IN (
                SELECT id FROM execution_waits
                WHERE kind = 'poll' AND next_check_at <= now() AND deadline > now()
                ORDER BY next_check_at
                LIMIT $1
                FOR UPDATE SKIP LOCKED
            )
            RETURNING {_WAIT_COLUMNS}
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, limit)
        return [Wait.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def take_due_reminders(self, limit: int) -> list[Wait]:
        """Waits for events whose reminder is due; the next one is moved at once (a lease).

        ``FOR UPDATE SKIP LOCKED``: two executor instances never send one reminder twice.
        """
        query = f"""
            UPDATE execution_waits w
            SET reminders_left = w.reminders_left - 1,
                next_check_at = CASE WHEN w.reminders_left > 1
                                     THEN now() + make_interval(secs => w.check_every_s) END
            WHERE w.id IN (
                SELECT id FROM execution_waits
                WHERE kind <> 'poll' AND reminders_left > 0
                  AND next_check_at <= now() AND deadline > now()
                ORDER BY next_check_at
                LIMIT $1
                FOR UPDATE SKIP LOCKED
            )
            RETURNING {_WAIT_COLUMNS}
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, limit)
        return [Wait.model_validate(dict(row)) for row in rows]
