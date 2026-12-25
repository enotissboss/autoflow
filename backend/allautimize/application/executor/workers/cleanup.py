"""History cleanup: finished runs older than ``EXECUTOR__HISTORY_DAYS`` are deleted once a day."""

from datetime import UTC, datetime, timedelta
from typing import ClassVar

from dishka import AsyncContainer

from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.repositories.postgresql.executions import ExecutionRepository
from allautimize.application.repositories.postgresql.transfer_claims import TransferClaimRepository
from allautimize.application.repositories.redis.dedup import Dedup
from allautimize.application.repositories.redis.locks import RedisLock
from allautimize.core.logger import get_logger
from allautimize.core.settings import settings

__all__ = ["CleanupWorker"]

logger = get_logger(__name__)


class CleanupWorker(BaseWorker):
    """Once a day one instance deletes old finished runs (with their steps) in batches.

    Every hour each instance tries: the lock ``executor:cleanup`` lets one of them work, the
    mark of the day (``dedup:cleanup:<date>``) keeps it to once a day. Waits that are out are
    resolved by ``workers/wait_timeouts.py``.
    """

    name: ClassVar[str] = "cleanup"
    interval: ClassVar[float] = 3600.0
    #: str: Lock of the instance that cleans up.
    LOCK = "executor:cleanup"
    #: int: Life of the lock, ms.
    LOCK_TTL_MS = 30 * 60 * 1000
    #: int: Runs deleted by one query: short transactions, the database stays responsive.
    BATCH = 1000

    async def iteration(self, request: AsyncContainer) -> None:
        """Delete the old history if no instance did it today."""
        locks = await request.get(RedisLock)
        token = await locks.acquire(self.LOCK, self.LOCK_TTL_MS)
        if token is None:
            return  # another instance cleans up
        try:
            today = f"cleanup:{datetime.now(UTC):%Y-%m-%d}"
            if not await (await request.get(Dedup)).first_time(today, 2 * 24 * 3600):
                return
            await self._delete(await request.get(ExecutionRepository))
            await self._forget_claims(await request.get(TransferClaimRepository))
        finally:
            await locks.release(self.LOCK, token)

    async def _delete(self, executions: ExecutionRepository) -> None:
        before = datetime.now(UTC) - timedelta(days=settings.EXECUTOR.HISTORY_DAYS)
        deleted = 0
        while True:
            batch = await executions.delete_finished_before(before, self.BATCH)
            deleted += batch
            if batch < self.BATCH:
                break
        logger.info("Old runs deleted.", extra={"context": {"deleted": deleted}})

    @staticmethod
    async def _forget_claims(claims: TransferClaimRepository) -> None:
        """Transfers counted by «Ждать перевод» are kept as long as the history."""
        before = datetime.now(UTC) - timedelta(days=settings.EXECUTOR.HISTORY_DAYS)
        deleted = await claims.delete_before(before)
        logger.info("Old transfer claims deleted.", extra={"context": {"deleted": deleted}})
