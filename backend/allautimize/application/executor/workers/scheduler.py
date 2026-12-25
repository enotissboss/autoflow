"""Scheduler: starts automations with triggers by time."""

import time
from datetime import UTC, datetime
from typing import ClassVar

from dishka import AsyncContainer

from allautimize.application.blocks.base import ScheduleTriggerBlock, TriggerEvent, TriggerKind
from allautimize.application.executor.run_starter import RunStarter
from allautimize.application.executor.trigger_manager import ActiveTrigger, TriggerManager
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.repositories.redis.locks import RedisLock
from allautimize.application.repositories.redis.trigger_cursors import TriggerCursors
from allautimize.core.logger import get_logger
from allautimize.core.settings import settings

__all__ = ["ScheduleWorker"]

logger = get_logger(__name__)


class ScheduleWorker(BaseWorker):
    """Every 20 seconds the leader fires the moments between its last tick and now.

    Only one executor instance (the holder of ``executor:scheduler:leader``) fires; the
    others wait to take over. The last tick is in Redis, so after a pause the moments
    missed are caught up — not older than ``EXECUTOR__SCHEDULE_CATCHUP`` and at most one
    run per trigger. The key ``schedule:<automation_id>:<moment>`` keeps runs unique.
    """

    name: ClassVar[str] = "scheduler"
    interval: ClassVar[float] = 20.0
    #: str: Lock of the leader.
    LEADER_LOCK = "executor:scheduler:leader"
    #: int: Life of the leader lock, ms: three ticks without the leader → another one takes it.
    LEADER_TTL_MS = 60_000

    def __init__(self, container: AsyncContainer, manager: TriggerManager) -> None:
        """Init.

        Args:
            container: Container of the process.
            manager: Index of the triggers.
        """
        super().__init__(container)
        self._manager = manager
        self._leader_token: str | None = None

    async def iteration(self, request: AsyncContainer) -> None:
        """Fire the moments of the schedules that came since the last tick."""
        if not await self._lead(await request.get(RedisLock)):
            return
        cursors = await request.get(TriggerCursors)
        starter = await request.get(RunStarter)
        now = time.time()
        last = await cursors.last_schedule_tick()
        # First start: nothing to catch up. After a pause: not older than the catch-up window.
        since = max(last if last is not None else now, now - settings.EXECUTOR.SCHEDULE_CATCHUP)
        after = datetime.fromtimestamp(since, UTC)
        until = datetime.fromtimestamp(now, UTC)
        for trigger in self._manager.schedules():
            try:
                await self._fire(starter, trigger, after, until)
            except Exception:  # boundary: one broken schedule does not stop the others
                logger.exception(
                    "Schedule trigger failed.",
                    extra={"context": {"automation_id": str(trigger.automation_id)}},
                )
        await cursors.set_last_schedule_tick(now)

    async def on_stop(self) -> None:
        """Give the leadership away at once."""
        if self._leader_token is None:
            return
        async with self._container() as request:
            await (await request.get(RedisLock)).release(self.LEADER_LOCK, self._leader_token)
        self._leader_token = None

    async def _lead(self, locks: RedisLock) -> bool:
        """Keep or take the leadership."""
        if self._leader_token is not None:
            if await locks.extend(self.LEADER_LOCK, self._leader_token, self.LEADER_TTL_MS):
                return True
            logger.warning("Scheduler leadership lost.")
            self._leader_token = None
        self._leader_token = await locks.acquire(self.LEADER_LOCK, self.LEADER_TTL_MS)
        if self._leader_token is not None:
            logger.info("Scheduler leadership taken.")
        return self._leader_token is not None

    @staticmethod
    async def _fire(
        starter: RunStarter, trigger: ActiveTrigger, after: datetime, until: datetime
    ) -> None:
        """Start the last moment of the trigger in ``(after, until]``, if there is one."""
        block = trigger.block
        if not isinstance(block, ScheduleTriggerBlock):
            return
        moment = None
        candidate = block.next_fire_at(trigger.settings, after)
        while candidate <= until:
            moment = candidate
            candidate = block.next_fire_at(trigger.settings, candidate)
        if moment is None:
            return
        event = TriggerEvent(TriggerKind.SCHEDULE, {"scheduled_at": moment.isoformat()})
        output = block.matches(trigger.settings, event)
        if output is None:
            return
        data = output.model_dump(mode="json", by_alias=True)
        if not trigger.passes(data):
            return  # every path after the trigger ends at once: no run, no limit spent
        await starter.start(
            trigger.automation_id,
            trigger.version,
            data,
            # Узел в ключе: два расписания одной автоматизации в одну минуту — два запуска.
            dedup_key=(
                f"schedule:{trigger.automation_id}:{trigger.node_id}:"
                f"{moment.astimezone(UTC).isoformat()}"
            ),
            owner_id=trigger.owner_id,
            trigger_node_id=trigger.node_id,
        )
