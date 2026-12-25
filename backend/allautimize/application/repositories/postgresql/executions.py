"""Repository of the ``executions`` and ``execution_steps`` tables."""

from datetime import datetime
from uuid import UUID

import asyncpg

from allautimize.application.models.db.executions import (
    CreateExecutionCommand,
    Execution,
    ExecutionDetail,
    ExecutionStatus,
    ExecutionStep,
    ExecutionSummary,
    LastExecution,
    SaveStepCommand,
)
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = ["ExecutionRepository"]

_EXECUTION_COLUMNS = """
    e.id, e.automation_id, e.version, e.draft_graph, e.status, e.is_test,
    e.trigger_payload, e.trigger_node_id, e.error, e.started_at, e.finished_at, e.duration_ms
"""

_SUMMARY_COLUMNS = """
    e.id, e.automation_id, a.name AS automation_name, e.version, e.status, e.is_test,
    e.started_at, e.finished_at, e.duration_ms, e.error,
    (SELECT u.name FROM users u WHERE u.id = e.started_by) AS started_by_name
"""

_STEP_COLUMNS = """
    s.execution_id, s.node_id, s.block_type, s.status, s.port, s.input, s.output,
    s.error, s.attempts, s.started_at, s.duration_ms
"""

#: str: The trigger payload of runs becomes the summary of their trigger step (it runs before
#: :data:`_SCRUB_STEPS`, while the steps still have their summaries).
_SCRUB_TRIGGER = """
    UPDATE executions AS e
    SET trigger_payload = COALESCE(
        (SELECT s.summary -> 'output' FROM execution_steps s
         WHERE s.execution_id = e.id AND s.summary ->> 'trigger' = 'true'
         LIMIT 1),
        '{}'::jsonb
    )
    WHERE e.id = ANY($1::uuid[])
"""
#: str: Inputs and outputs of the steps of runs become their summaries.
_SCRUB_STEPS = """
    UPDATE execution_steps
    SET input = summary -> 'input', output = summary -> 'output', summary = NULL
    WHERE execution_id = ANY($1::uuid[])
"""

#: tuple[str, ...]: Final statuses: a finished run is not changed any more.
_FINAL_STATUSES = (ExecutionStatus.SUCCESS, ExecutionStatus.FAILED)


class ExecutionRepository(BaseRepository):
    """Runs of automations and their steps.

    The writer is the executor (CLAUDE.md §3). The only exception: the API creates the
    ``queued`` row of a test run (CLAUDE.md §3, §13); everything after
    ``queued`` is written by the executor. History of deleted
    automations stays readable by id. History is kept 30 days — cleanup is stage 10.
    """

    @handle_exception
    async def create(self, cmd: CreateExecutionCommand) -> Execution:
        """Queue a run.

        Raises:
            ForeignKeyViolation: No such automation or version.
        """
        query = f"""
            INSERT INTO executions AS e
                (automation_id, version, draft_graph, is_test, trigger_payload, started_by,
                 trigger_node_id)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            RETURNING {_EXECUTION_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                query,
                cmd.automation_id,
                cmd.version,
                cmd.draft_graph,
                cmd.is_test,
                cmd.trigger_payload,
                cmd.started_by,
                cmd.trigger_node_id,
            )
        return Execution.model_validate(dict(row))

    @handle_exception
    async def get(self, execution_id: UUID) -> Execution:
        """Get a run for the executor (with the draft snapshot and the payload).

        Raises:
            EmptyResult: No such run.
        """
        query = f"SELECT {_EXECUTION_COLUMNS} FROM executions e WHERE e.id = $1"
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, execution_id)
        if row is None:
            raise EmptyResult
        return Execution.model_validate(dict(row))

    @handle_exception
    async def mark_running(self, execution_id: UUID) -> Execution:
        """Move a queued run to ``running``. Repeated delivery of a running run is allowed.

        Raises:
            EmptyResult: No such run, or it is already finished.
        """
        query = f"""
            UPDATE executions AS e
            SET status = 'running'
            WHERE e.id = $1 AND e.status IN ('queued', 'running')
            RETURNING {_EXECUTION_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, execution_id)
        if row is None:
            raise EmptyResult
        return Execution.model_validate(dict(row))

    @handle_exception
    async def finish(
        self,
        execution_id: UUID,
        status: ExecutionStatus,
        error: str | None = None,
    ) -> Execution:
        """Finish a run: final status, end time and duration.

        Data of a run live only while it goes on: in the same transaction the inputs and
        outputs of the steps and the trigger payload of a successful working run are replaced
        with their summaries (``execution_steps.summary``). A failed working run keeps its data
        for ``EXECUTOR__FAILED_DATA_DAYS`` (:meth:`scrub_failed_before`); a test run keeps
        everything.

        Args:
            execution_id: Run.
            status: ``success`` or ``failed``.
            error: Text of the error for the user (only for ``failed``).

        Raises:
            ValueError: ``status`` is not final.
            EmptyResult: No such run, or it is already finished.
        """
        if status not in _FINAL_STATUSES:
            raise ValueError(f"Run can be finished only as success/failed, not {status}.")
        query = f"""
            UPDATE executions AS e
            SET status = $2,
                error = $3,
                finished_at = now(),
                duration_ms = (extract(epoch FROM now() - e.started_at) * 1000)::integer
            WHERE e.id = $1 AND e.status NOT IN ('success', 'failed')
            RETURNING {_EXECUTION_COLUMNS}
        """
        async with self.session_factory() as conn, conn.transaction():
            row = await conn.fetchrow(query, execution_id, status, error)
            if row is None:
                raise EmptyResult
            if not row["is_test"] and status != ExecutionStatus.FAILED:
                await self._scrub(conn, [execution_id])
        return Execution.model_validate(dict(row))

    @staticmethod
    async def _scrub(conn: asyncpg.Connection, execution_ids: list[UUID]) -> None:
        """Replace the data of finished runs with their summaries (in the caller's transaction)."""
        await conn.execute(_SCRUB_TRIGGER, execution_ids)
        await conn.execute(_SCRUB_STEPS, execution_ids)

    @handle_exception
    async def save_step(self, cmd: SaveStepCommand) -> ExecutionStep:
        """Save the result of a node; a repeated node (redelivery) overwrites its step.

        Raises:
            ForeignKeyViolation: No such run.
        """
        query = f"""
            INSERT INTO execution_steps AS s
                (execution_id, node_id, block_type, status, port, input, output,
                 error, attempts, started_at, duration_ms, summary)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
            ON CONFLICT (execution_id, node_id) DO UPDATE
            SET block_type = EXCLUDED.block_type,
                status = EXCLUDED.status,
                port = EXCLUDED.port,
                input = EXCLUDED.input,
                output = EXCLUDED.output,
                summary = EXCLUDED.summary,
                error = EXCLUDED.error,
                attempts = EXCLUDED.attempts,
                started_at = EXCLUDED.started_at,
                duration_ms = EXCLUDED.duration_ms
            RETURNING {_STEP_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                query,
                cmd.execution_id,
                cmd.node_id,
                cmd.block_type,
                cmd.status,
                cmd.port,
                cmd.input,
                cmd.output,
                cmd.error,
                cmd.attempts,
                cmd.started_at,
                cmd.duration_ms,
                cmd.summary,
            )
        return ExecutionStep.model_validate(dict(row))

    @handle_exception
    async def list_steps(self, execution_id: UUID) -> list[ExecutionStep]:
        """Steps already saved for a run: the executor continues after a redelivery.

        Args:
            execution_id: Run.

        Returns:
            Steps in the order they started.
        """
        query = f"""
            SELECT {_STEP_COLUMNS}
            FROM execution_steps s
            WHERE s.execution_id = $1
            ORDER BY s.started_at, s.id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, execution_id)
        return [ExecutionStep.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def get_detail(self, execution_id: UUID, owner_id: UUID | None) -> ExecutionDetail:
        """Get a run with its steps for the history page.

        Args:
            execution_id: Run.
            owner_id: The user: own personal and group automations (``None`` — admin).

        Raises:
            EmptyResult: No such run, or it belongs to another user.
        """
        query = f"""
            SELECT {_SUMMARY_COLUMNS}, e.trigger_payload, e.trigger_node_id
            FROM executions e
            JOIN automations a ON a.id = e.automation_id
            WHERE e.id = $1 AND ($2::uuid IS NULL OR (a.group_id IS NULL AND a.owner_id = $2)
                 OR a.group_id IN (SELECT m.group_id FROM group_members m WHERE m.user_id = $2))
        """
        steps_query = f"""
            SELECT {_STEP_COLUMNS}
            FROM execution_steps s
            WHERE s.execution_id = $1
            ORDER BY s.started_at, s.id
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, execution_id, owner_id)
            if row is None:
                raise EmptyResult
            steps = await conn.fetch(steps_query, execution_id)
        return ExecutionDetail.model_validate(
            {**dict(row), "steps": [dict(step) for step in steps]},
        )

    @handle_exception
    async def list_page(
        self,
        owner_id: UUID | None,
        automation_id: UUID | None,
        status: ExecutionStatus | None,
        started_from: datetime | None,
        started_to: datetime | None,
        limit: int,
        offset: int,
        group_id: UUID | None = None,
    ) -> tuple[list[ExecutionSummary], int]:
        """Runs, newest first.

        Args:
            owner_id: The user: own personal and group automations (``None`` — all, admin).
            automation_id: Only runs of this automation (``None`` — all).
            status: Only runs with this status (``None`` — any).
            started_from: Only runs started at or after this moment.
            started_to: Only runs started before this moment.
            limit: Page size.
            offset: Rows to skip.
            group_id: Space when ``automation_id`` is not given: the group, or ``None`` — personal.

        Returns:
            Page of runs and the total number of matching runs.
        """
        where = """
            ($1::uuid IS NULL OR (a.group_id IS NULL AND a.owner_id = $1)
                 OR a.group_id IN (SELECT m.group_id FROM group_members m WHERE m.user_id = $1))
            AND ($2::uuid IS NULL OR e.automation_id = $2)
            AND ($3::text IS NULL OR e.status = $3)
            AND ($4::timestamptz IS NULL OR e.started_at >= $4)
            AND ($5::timestamptz IS NULL OR e.started_at < $5)
            AND ($2::uuid IS NOT NULL OR a.group_id IS NOT DISTINCT FROM $8::uuid)
        """
        query = f"""
            SELECT {_SUMMARY_COLUMNS}
            FROM executions e
            JOIN automations a ON a.id = e.automation_id
            WHERE {where}
            ORDER BY e.started_at DESC, e.id
            LIMIT $6 OFFSET $7
        """
        count_query = f"""
            SELECT count(*)
            FROM executions e
            JOIN automations a ON a.id = e.automation_id
            WHERE {where}
        """
        async with self.session_factory() as conn:
            args = (owner_id, automation_id, status, started_from, started_to)
            rows = await conn.fetch(query, *args, limit, offset, group_id)
            total: int = await conn.fetchval(count_query.replace("$8", "$6"), *args, group_id)
        return [ExecutionSummary.model_validate(dict(row)) for row in rows], total

    @handle_exception
    async def list_stuck(self, older_than_s: int, limit: int) -> list[tuple[UUID, ExecutionStatus]]:
        """Runs ``queued``/``running`` started long ago: candidates for the reconcile.

        Whether a run is really stuck (no instance executes it) decides the run lock.
        """
        query = """
            SELECT e.id, e.status FROM executions e
            WHERE e.status IN ('queued', 'running')
              AND e.started_at < now() - make_interval(secs => $1)
            ORDER BY e.started_at
            LIMIT $2
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, older_than_s, limit)
        return [(row["id"], ExecutionStatus(row["status"])) for row in rows]

    @handle_exception
    async def health_counts(self, stuck_after_s: int) -> tuple[int, int]:
        """Runs of all users: failed in the last 24 hours, and queued/running for too long."""
        query = """
            SELECT
                count(*) FILTER (WHERE status = 'failed' AND started_at > now() - interval '1 day'),
                count(*) FILTER (WHERE status IN ('queued', 'running')
                                   AND started_at < now() - make_interval(secs => $1))
            FROM executions
            WHERE started_at > now() - interval '7 days'
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, stuck_after_s)
        return int(row[0]), int(row[1])

    @handle_exception
    async def count_running(self, owner_id: UUID) -> int:
        """Runs of a user's automations being executed now."""
        query = """
            SELECT count(*) FROM executions e
            JOIN automations a ON a.id = e.automation_id
            LEFT JOIN groups g ON g.id = a.group_id
            WHERE e.status = 'running' AND coalesce(g.owner_id, a.owner_id) = $1
        """
        async with self.session_factory() as conn:
            count: int = await conn.fetchval(query, owner_id)
        return count

    @handle_exception
    async def requeue(self, execution_id: UUID) -> bool:
        """Put a ``running`` run of a dead instance back to ``queued``.

        Returns:
            Whether the run was ``running``.
        """
        query = "UPDATE executions SET status = 'queued' WHERE id = $1 AND status = 'running'"
        async with self.session_factory() as conn:
            result: str = await conn.execute(query, execution_id)
        return result.endswith(" 1")

    @handle_exception
    async def delete_finished_before(self, before: datetime, limit: int) -> int:
        """Delete finished runs started before a moment, with their steps (history cleanup).

        Returns:
            How many runs were deleted (at most ``limit``).
        """
        query = """
            DELETE FROM executions WHERE id IN (
                SELECT e.id FROM executions e
                WHERE e.status IN ('success', 'failed') AND e.started_at < $1
                LIMIT $2
            )
        """
        async with self.session_factory() as conn:
            result: str = await conn.execute(query, before, limit)
        return int(result.split()[-1])

    @handle_exception
    async def scrub_failed_before(self, before: datetime, limit: int) -> int:
        """Replace the data of failed working runs finished before a moment with their summaries.

        A failed run keeps its data for a while to look into the failure (:meth:`finish`);
        test runs and runs saved before the summaries (no ``summary``) are not touched.

        Returns:
            How many runs were cleaned (at most ``limit``).
        """
        query = """
            SELECT e.id FROM executions e
            WHERE e.status = 'failed' AND NOT e.is_test AND e.finished_at < $1
              AND EXISTS (SELECT 1 FROM execution_steps s
                          WHERE s.execution_id = e.id AND s.summary IS NOT NULL)
            LIMIT $2
            FOR UPDATE OF e SKIP LOCKED
        """
        async with self.session_factory() as conn, conn.transaction():
            ids = [row["id"] for row in await conn.fetch(query, before, limit)]
            if ids:
                await self._scrub(conn, ids)
        return len(ids)

    @handle_exception
    async def last_for_automations(self, automation_ids: list[UUID]) -> dict[UUID, LastExecution]:
        """Last run of each automation, for the automations list.

        Returns:
            ``automation_id`` → last run; automations without runs are absent.
        """
        query = """
            SELECT DISTINCT ON (e.automation_id)
                   e.automation_id, e.id, e.status, e.started_at
            FROM executions e
            WHERE e.automation_id = ANY($1::uuid[])
            ORDER BY e.automation_id, e.started_at DESC, e.id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, automation_ids)
        result = [LastExecution.model_validate(dict(row)) for row in rows]
        return {last.automation_id: last for last in result}
