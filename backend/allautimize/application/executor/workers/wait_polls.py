"""Polls of waits: «Ждать перевод» asks its explorer every N minutes."""

from typing import ClassVar

from dishka import AsyncContainer

from allautimize.application.blocks.base import BlockError, PollingWaitBlock
from allautimize.application.executor.context import CredentialSecrets
from allautimize.application.executor.explorers import ExplorerClients, PollRunContext
from allautimize.application.executor.wait_resolver import WaitResolver
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.models.db.waits import Wait
from allautimize.application.repositories.postgresql.executions import ExecutionRepository
from allautimize.application.repositories.postgresql.transfer_claims import TransferClaimRepository
from allautimize.application.repositories.postgresql.waits import WaitRepository
from allautimize.application.repositories.redis.rate_limiter import RateLimiter
from allautimize.core.logger import get_logger
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = ["WaitPollWorker"]

logger = get_logger(__name__)


class WaitPollWorker(BaseWorker):
    """Every 15 seconds checks the polls whose time has come.

    ``WaitRepository.take_due_polls`` moves the next check of a poll before it is checked, so
    two instances never check one poll at once, and a poll whose check failed waits for its
    next turn. The deadline is resolved by ``workers/wait_timeouts.py``.
    """

    name: ClassVar[str] = "wait_polls"
    interval: ClassVar[float] = 15.0
    #: int: Polls checked in one iteration.
    BATCH = 50

    async def iteration(self, request: AsyncContainer) -> None:
        """Check the due polls; a fitting result goes on with the run."""
        waits = await request.get(WaitRepository)
        resolver = await request.get(WaitResolver)
        for wait in await waits.take_due_polls(self.BATCH):
            context = {"execution_id": str(wait.execution_id), "node_id": wait.node_id}
            try:
                await self._check(request, resolver, wait)
            except BlockError as error:  # the next check tries again; the deadline ends it
                logger.warning(
                    "Poll check failed.", extra={"context": {**context, "error": error.message}}
                )
            except Exception:  # boundary: one broken poll does not stop the others
                logger.exception("Poll check failed unexpectedly.", extra={"context": context})

    @staticmethod
    async def _check(request: AsyncContainer, resolver: WaitResolver, wait: Wait) -> None:
        """One check of a poll.

        Raises:
            BlockError: The source is unavailable, or the settings or the key are wrong.
        """
        block = resolver.block_of(wait)
        if not isinstance(block, PollingWaitBlock):
            return  # unknown block: the deadline resolves the wait
        try:
            execution = await (await request.get(ExecutionRepository)).get(wait.execution_id)
        except EmptyResult:
            return  # the run is deleted with its wait
        ctx = PollRunContext(
            wait,
            execution.automation_id,
            await request.get(CredentialSecrets),
            await request.get(ExplorerClients),
            await request.get(RateLimiter),
            await request.get(TransferClaimRepository),
        )
        result = await block.poll(block.parse_settings(wait.settings), ctx)
        if result is not None:
            await resolver.event(wait, result)
