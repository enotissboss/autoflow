"""Repository of the ``automation_values`` table: values of an automation between runs."""

from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

import asyncpg

from allautimize.application.blocks.base import FatalError
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)

__all__ = ["ValuesRepository"]


class ValuesRepository(BaseRepository):
    """«Запомнить / Взять значение» (ТЗ «блоки», этап Д). Values are texts; numbers too."""

    @handle_exception
    async def get(self, automation_id: UUID, key: str) -> str | None:
        """The value, or ``None`` if nothing was remembered."""
        query = "SELECT value FROM automation_values WHERE automation_id = $1 AND key = $2"
        async with self.session_factory() as conn:
            value: str | None = await conn.fetchval(query, automation_id, key)
        return value

    @handle_exception
    async def set(self, automation_id: UUID, key: str, value: str) -> str:
        """Remember the value (replace)."""
        query = """
            INSERT INTO automation_values (automation_id, key, value) VALUES ($1, $2, $3)
            ON CONFLICT (automation_id, key) DO UPDATE SET value = $3, updated_at = now()
            RETURNING value
        """
        async with self.session_factory() as conn:
            stored: str = await conn.fetchval(query, automation_id, key, value)
        return stored

    async def add(self, automation_id: UUID, key: str, delta: float) -> str:
        """Add to a number atomically (no lost steps with two executor replicas); empty is 0.

        Raises:
            FatalError: The remembered value is not a number.
        """
        query = """
            INSERT INTO automation_values AS v (automation_id, key, value)
            VALUES ($1, $2, trim_scale($3::numeric)::text)
            ON CONFLICT (automation_id, key) DO UPDATE
            SET value = trim_scale(coalesce(nullif(v.value, '')::numeric, 0) + $3::numeric)::text,
                updated_at = now()
            RETURNING value
        """
        try:
            async with self.session_factory() as conn:
                stored: str = await conn.fetchval(query, automation_id, key, str(delta))
        except asyncpg.InvalidTextRepresentationError as error:
            raise FatalError(f"В «{key}» запомнено не число — прибавлять нельзя") from error
        return stored

    # ── data: lists, records, «уже было» (TZ-controls, этап 3) ──

    @handle_exception
    async def get_data(self, automation_id: UUID, key: str) -> Any | None:
        """The data of a key, or ``None``: nothing stored, or its time is out."""
        query = """
            SELECT data FROM automation_values
            WHERE automation_id = $1 AND key = $2 AND (expires_at IS NULL OR expires_at > now())
        """
        async with self.session_factory() as conn:
            return await conn.fetchval(query, automation_id, key)

    @handle_exception
    async def update_data(
        self,
        automation_id: UUID,
        key: str,
        change: Callable[[Any | None], Any],
        expires_at: datetime | None,
    ) -> Any:
        """Change the data of a key under a lock of its row: two runs at once (two executor
        replicas) do not lose each other's changes.

        Args:
            automation_id: Automation of the key.
            key: Name of the key.
            change: Old data (``None`` — nothing, or the time is out) → new data.
            expires_at: Time of the key after the change (``None`` — kept forever).

        Returns:
            The new data.
        """
        async with self.session_factory() as conn, conn.transaction():
            await conn.execute(
                "INSERT INTO automation_values (automation_id, key) VALUES ($1, $2) "
                "ON CONFLICT (automation_id, key) DO NOTHING",
                automation_id,
                key,
            )
            row = await conn.fetchrow(
                "SELECT data, expires_at <= now() AS expired FROM automation_values "
                "WHERE automation_id = $1 AND key = $2 FOR UPDATE",
                automation_id,
                key,
            )
            old = None if row is None or row["expired"] else row["data"]
            new = change(old)
            await conn.execute(
                "UPDATE automation_values SET data = $3, expires_at = $4, updated_at = now() "
                "WHERE automation_id = $1 AND key = $2",
                automation_id,
                key,
                new,
                expires_at,
            )
        return new

    @handle_exception
    async def forget(self, automation_id: UUID, key: str) -> bool:
        """Forget a key; whether it was there."""
        query = "DELETE FROM automation_values WHERE automation_id = $1 AND key = $2"
        async with self.session_factory() as conn:
            result: str = await conn.execute(query, automation_id, key)
        return result.endswith(" 1")

    @handle_exception
    async def delete_expired(self, limit: int) -> int:
        """Delete keys whose time is out (history cleanup), at most ``limit``."""
        query = """
            DELETE FROM automation_values WHERE ctid IN (
                SELECT ctid FROM automation_values
                WHERE expires_at IS NOT NULL AND expires_at <= now() LIMIT $1
            )
        """
        async with self.session_factory() as conn:
            result: str = await conn.execute(query, limit)
        return int(result.split()[-1])
