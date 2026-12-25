"""Reconcile: triggers follow the database, stuck runs go on (or fail after a few tries)."""

from typing import ClassVar
from uuid import UUID

from dishka import AsyncContainer

from allautimize.application.executor.engine import run_lock_key
from allautimize.application.executor.metrics import ExecutorMetrics
from allautimize.application.executor.trigger_manager import TriggerManager
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.models.db.executions import ExecutionStatus
from allautimize.application.models.messages.runs import RunMessage
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.executions import ExecutionRepository
from allautimize.application.repositories.rabbitmq.publishers import RunPublisher
from allautimize.application.repositories.redis.locks import RedisLock
from allautimize.application.repositories.redis.rate_limiter import RateLimiter
from allautimize.core.logger import get_logger

__all__ = ["Reconciler"]

logger = get_logger(__name__)


class Reconciler(BaseWorker):
    """Every minute: the index of triggers from the database and stuck runs.

    - Triggers: covers control events lost while the executor or RabbitMQ was down.
    - Stuck runs: a run ``queued`` (its task was not published or was lost) or ``running``
      (the instance died) that nobody executes — no run lock — at :attr:`STUCK_CHECKS`
      reconciles in a row (longer than the longest step) is queued and published again; the
      run lock of the engine keeps it from running twice. A run that got stuck more than
      :attr:`MAX_REQUEUES` times a day (it crashes the executor) fails: «Запуск прерван».
    - History cleanup is ``workers/cleanup.py``.
    """

    name: ClassVar[str] = "reconciler"
    interval: ClassVar[float] = 60.0
    #: int: A run younger than this is not checked: its task is normally on the way, seconds.
    STUCK_AFTER = 120
    #: int: Runs checked in one reconcile.
    STUCK_BATCH = 100
    #: int: Reconciles in a row a run is seen without its lock before it is published again.
    STUCK_CHECKS = 3
    #: int: How many times a day a run may be published again before it fails.
    MAX_REQUEUES = 3

    def __init__(
        self, container: AsyncContainer, manager: TriggerManager, metrics: ExecutorMetrics
    ) -> None:
        """Init.

        Args:
            container: Container of the process.
            manager: Index of the triggers.
            metrics: Metrics of the process.
        """
        super().__init__(container)
        self._manager = manager
        self._metrics = metrics
        # Runs seen without a lock → reconciles in a row.
        self._suspects: dict[UUID, int] = {}

    async def reconcile(self) -> None:
        """Make the index equal to the database once (used on start, before the workers)."""
        async with self._container() as request:
            await self._triggers(request)
        logger.info("Triggers reconciled.", extra={"context": {"active": len(self._manager)}})

    async def iteration(self, request: AsyncContainer) -> None:
        """Triggers and stuck runs."""
        await self._triggers(request)
        await self._stuck_runs(request)

    async def _triggers(self, request: AsyncContainer) -> None:
        automations = await request.get(AutomationRepository)
        self._manager.replace(await automations.list_active())
        self._metrics.set_active_triggers(len(self._manager))

    async def _stuck_runs(self, request: AsyncContainer) -> None:
        executions = await request.get(ExecutionRepository)
        locks = await request.get(RedisLock)
        runs = await request.get(RunPublisher)
        limiter = await request.get(RateLimiter)
        suspects: dict[UUID, int] = {}
        for execution_id, status in await executions.list_stuck(self.STUCK_AFTER, self.STUCK_BATCH):
            if await locks.held(run_lock_key(execution_id)):
                continue  # an instance executes it
            seen = self._suspects.get(execution_id, 0) + 1
            if seen < self.STUCK_CHECKS:
                suspects[execution_id] = seen  # look again at the next reconcile
                continue
            context = {"execution_id": str(execution_id), "status": str(status)}
            if await limiter.hit(f"requeue:{execution_id}", self.MAX_REQUEUES, 24 * 3600):
                logger.error(
                    "Stuck run fails: published again too often.", extra={"context": context}
                )
                await executions.finish(
                    execution_id,
                    ExecutionStatus.FAILED,
                    "Запуск прерван: выполнение несколько раз обрывалось на сервере",
                )
                continue
            if status == ExecutionStatus.RUNNING:
                await executions.requeue(execution_id)
            logger.warning("Stuck run is published again.", extra={"context": context})
            await runs.publish(RunMessage(execution_id=execution_id))
        self._suspects = suspects
