"""Start of a run by a trigger: deduplication → ``queued`` row → task in RabbitMQ."""

from typing import Any
from uuid import UUID

from allautimize.application.models.db.executions import CreateExecutionCommand, ExecutionStatus
from allautimize.application.models.messages.runs import RunMessage
from allautimize.application.repositories.postgresql.executions import ExecutionRepository
from allautimize.application.repositories.rabbitmq.publishers import RunPublisher
from allautimize.application.repositories.redis.dedup import Dedup
from allautimize.application.repositories.redis.rate_limiter import RateLimiter
from allautimize.core.logger import get_logger
from allautimize.core.settings import settings

__all__ = ["RunStarter"]

logger = get_logger(__name__)


class RunStarter:
    """Starts runs of switched-on automations (schedule, Telegram).

    ``Scope.REQUEST``: uses the repositories of one iteration of a worker.
    """

    #: int: How long a handled event is remembered, seconds (2 days covers any catch-up).
    DEDUP_TTL = 2 * 24 * 3600

    def __init__(
        self,
        executions: ExecutionRepository,
        runs: RunPublisher,
        dedup: Dedup,
        limiter: RateLimiter,
    ) -> None:
        """Init.

        Args:
            executions: Runs repository.
            runs: Publisher of run tasks.
            dedup: Deduplication shared by the executor instances.
            limiter: Starts per minute of a user (stage 13).
        """
        self._executions = executions
        self._runs = runs
        self._dedup = dedup
        self._limiter = limiter

    async def start(
        self,
        automation_id: UUID,
        version: int,
        payload: dict[str, Any],
        dedup_key: str,
        owner_id: UUID,
        trigger_node_id: str | None = None,
        limited: bool = True,
    ) -> UUID | None:
        """Queue a run of a version once per event, within the starts per minute of the owner.

        Over the limit the first run of the minute is saved as ``failed`` «Превышен лимит
        запусков» (the user sees why), the others of the minute are only logged: a flood of
        messages does not flood the history.

        Args:
            automation_id: Automation.
            version: Version that runs.
            payload: Output of the trigger (JSON).
            dedup_key: Event, e.g. ``schedule:<automation_id>:<moment>``.
            owner_id: Owner of the automation: the limit is counted for them.
            trigger_node_id: Trigger node that fired (an automation may have several).
            limited: Count the start in the starts per minute; ``False`` — runs started by a
                run («Запустить для каждого»): their number is limited by the block.

        Returns:
            Id of the run, or ``None`` if the event was already handled.
        """
        if not await self._dedup.first_time(dedup_key, self.DEDUP_TTL):
            return None
        limit = settings.EXECUTOR.USER_STARTS_PER_MINUTE
        over = await self._limiter.hit(f"runs:{owner_id}", limit, 60) if limited else None
        if over is not None:
            return await self._refuse(
                automation_id, version, payload, owner_id, limit, over, trigger_node_id
            )
        try:
            execution = await self._executions.create(
                CreateExecutionCommand(
                    automation_id=automation_id,
                    version=version,
                    trigger_payload=payload,
                    trigger_node_id=trigger_node_id,
                )
            )
        except Exception:
            # Запуск не создан — событие можно обработать ещё раз.
            await self._dedup.forget(dedup_key)
            raise
        context = {"automation_id": str(automation_id), "execution_id": str(execution.id)}
        logger.info("Run queued by a trigger.", extra={"context": context})
        try:
            await self._runs.publish(RunMessage(execution_id=execution.id))
        except Exception as error:  # boundary: the queued row stays (republish — stage 10)
            logger.warning(
                "Run task is not published, it stays queued.",
                extra={"context": {**context, "error": repr(error)}},
            )
        return execution.id

    async def _refuse(
        self,
        automation_id: UUID,
        version: int,
        payload: dict[str, Any],
        owner_id: UUID,
        limit: int,
        retry_after: int,
        trigger_node_id: str | None = None,
    ) -> UUID | None:
        """Over the starts per minute: one ``failed`` run per minute, the rest only logged."""
        context = {"automation_id": str(automation_id), "owner_id": str(owner_id)}
        logger.warning("Run is refused: too many starts.", extra={"context": context})
        if not await self._dedup.first_time(f"runs:over:{owner_id}", retry_after):
            return None
        execution = await self._executions.create(
            CreateExecutionCommand(
                automation_id=automation_id,
                version=version,
                trigger_payload=payload,
                trigger_node_id=trigger_node_id,
            )
        )
        await self._executions.finish(
            execution.id,
            ExecutionStatus.FAILED,
            f"Превышен лимит запусков: не больше {limit} в минуту. Часть событий пропущена.",
        )
        return execution.id
