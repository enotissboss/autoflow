"""Deadlines of waits: a run whose wait is out goes on through «Время вышло»."""

from typing import ClassVar

from dishka import AsyncContainer

from allautimize.application.executor.wait_resolver import WaitResolver
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.repositories.postgresql.waits import WaitRepository
from allautimize.core.logger import get_logger

__all__ = ["WaitTimeoutWorker"]

logger = get_logger(__name__)


class WaitTimeoutWorker(BaseWorker):
    """Every 15 seconds resolves the waits whose deadline has passed.

    Several instances may do it at once: a wait is resolved only once (``WaitRepository.resolve``).
    """

    name: ClassVar[str] = "wait_timeouts"
    interval: ClassVar[float] = 15.0
    #: int: Waits handled in one iteration.
    BATCH = 100

    async def iteration(self, request: AsyncContainer) -> None:
        """Resolve the expired waits."""
        waits = await request.get(WaitRepository)
        resolver = await request.get(WaitResolver)
        for wait in await waits.list_expired(self.BATCH):
            try:
                await resolver.timeout(wait)
            except Exception:  # boundary: one broken wait does not stop the others
                logger.exception(
                    "Wait timeout failed.",
                    extra={"context": {"execution_id": str(wait.execution_id)}},
                )
