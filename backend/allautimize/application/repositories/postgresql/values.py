"""Repository of the ``automation_values`` table: values of an automation between runs."""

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
