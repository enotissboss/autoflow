"""Reminders of waits: «Если нет ответа — напомнить» (TZ-controls, этап 6)."""

from typing import ClassVar

from dishka import AsyncContainer

from allautimize.application.blocks.base import BlockError
from allautimize.application.executor.engine import Engine
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.repositories.postgresql.waits import WaitRepository
from allautimize.core.logger import get_logger

__all__ = ["WaitReminderWorker"]

logger = get_logger(__name__)


class WaitReminderWorker(BaseWorker):
    """Every 15 seconds sends the reminders whose time has come.

    ``WaitRepository.take_due_reminders`` counts a reminder and moves the next one before it is
    sent, so two instances never send one twice; a reminder that failed is not repeated (the
    next one goes in its time), the wait goes on.
    """

    name: ClassVar[str] = "wait_reminders"
    interval: ClassVar[float] = 15.0
    #: int: Reminders sent in one iteration.
    BATCH = 50

    async def iteration(self, request: AsyncContainer) -> None:
        """Send the due reminders."""
        waits = await request.get(WaitRepository)
        engine = await request.get(Engine)
        for wait in await waits.take_due_reminders(self.BATCH):
            context = {"execution_id": str(wait.execution_id), "node_id": wait.node_id}
            try:
                await engine.remind(wait)
            except BlockError as error:
                logger.warning(
                    "Reminder not sent.", extra={"context": {**context, "error": error.message}}
                )
            except Exception:  # boundary: one broken reminder does not stop the others
                logger.exception("Reminder failed unexpectedly.", extra={"context": context})
