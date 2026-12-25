"""Repository of ``transfer_claims``: transfers counted by waits. Writer — executor."""

from datetime import datetime
from uuid import UUID

from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)

__all__ = ["TransferClaimRepository"]


class TransferClaimRepository(BaseRepository):
    """A transaction is counted by one run of an automation only («Ждать перевод»)."""

    @handle_exception
    async def claim(self, automation_id: UUID, tx_hash: str, execution_id: UUID) -> bool:
        """Count a transaction for a run.

        Returns:
            ``True`` — counted for this run now (or before by the same run); ``False`` — another
            run of the automation has it.
        """
        query = """
            WITH added AS (
                INSERT INTO transfer_claims (automation_id, tx_hash, execution_id)
                VALUES ($1, $2, $3)
                ON CONFLICT (automation_id, tx_hash) DO NOTHING
                RETURNING execution_id
            )
            SELECT execution_id FROM added
            UNION ALL
            SELECT execution_id FROM transfer_claims WHERE automation_id = $1 AND tx_hash = $2
            LIMIT 1
        """
        async with self.session_factory() as conn:
            owner: UUID | None = await conn.fetchval(query, automation_id, tx_hash, execution_id)
        return owner == execution_id

    @handle_exception
    async def delete_before(self, before: datetime) -> int:
        """Forget claims older than the history (cleanup).

        Returns:
            How many were deleted.
        """
        async with self.session_factory() as conn:
            result: str = await conn.execute(
                "DELETE FROM transfer_claims WHERE claimed_at < $1", before
            )
        return int(result.split()[-1])
