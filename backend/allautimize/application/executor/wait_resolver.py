"""End of a wait: the event came or the time is out — the run goes on (Р7)."""

from typing import Any

from allautimize.application.blocks.base import (
    TIMEOUT_PORT,
    BlockResult,
    FatalError,
    TriggerEvent,
    WaitBlock,
)
from allautimize.application.blocks.history import summarize
from allautimize.application.blocks.registry import BlockRegistry
from allautimize.application.models.db.waits import Wait
from allautimize.application.models.messages.runs import RunMessage
from allautimize.application.repositories.postgresql.waits import WaitRepository
from allautimize.application.repositories.rabbitmq.publishers import RunPublisher
from allautimize.core.logger import get_logger

__all__ = ["WaitResolver"]

logger = get_logger(__name__)


class WaitResolver:
    """Saves the result of a waiting node and queues its run again.

    ``Scope.REQUEST``: uses the repositories of a worker iteration.
    """

    def __init__(self, waits: WaitRepository, runs: RunPublisher, registry: BlockRegistry) -> None:
        """Init.

        Args:
            waits: Paused runs.
            runs: Publisher of run tasks.
            registry: Blocks of the waits.
        """
        self._waits = waits
        self._runs = runs
        self._registry = registry

    def block_of(self, wait: Wait) -> WaitBlock[Any, Any] | None:
        """Waiting block of the node (``None`` — unknown, e.g. removed from the registry)."""
        block = self._registry.get(wait.block_type, wait.block_version)
        return block if isinstance(block, WaitBlock) else None

    async def timeout(self, wait: Wait) -> None:
        """The deadline passed: the node goes on through «Время вышло»."""
        block = self.block_of(wait)
        result: BlockResult[Any] | None = None
        if block is not None:
            try:
                settings = block.parse_settings(wait.settings)
                result = (
                    block.on_answers(settings, wait.progress or {}, timed_out=True)
                    if block.collects_answers
                    else block.on_timeout(settings)
                )
            except FatalError:
                result = None
        if result is None:
            await self._resolve(wait, TIMEOUT_PORT, {"received": False})
        else:
            await self._resolve(
                wait, result.port, result.output.model_dump(mode="json", by_alias=True)
            )

    async def event(self, wait: Wait, result: BlockResult[Any]) -> None:
        """A fitting event came: the node goes on with its output."""
        await self._resolve(wait, result.port, result.output.model_dump(mode="json", by_alias=True))

    async def answer(self, wait: Wait, event: TriggerEvent) -> bool:
        """An answer for a wait that collects several: kept; the last one goes on with the run.

        Returns:
            The wait is over (all answered).
        """
        block = self.block_of(wait)
        if block is None or not block.collects_answers:
            return False
        try:
            settings = block.parse_settings(wait.settings)
        except FatalError:
            return False  # settings of an old version: the deadline resolves the wait
        answer = block.on_answer(settings, event)
        if answer is None:
            return False
        answers = await self._waits.add_answer(wait.id, *answer)
        if answers is None:
            return False  # answered already, or the wait is over
        result = block.on_answers(settings, answers, timed_out=False)
        if result is None:
            return False
        await self.event(wait, result)
        return True

    async def _resolve(self, wait: Wait, port: str, output: dict[str, Any]) -> None:
        context = {
            "execution_id": str(wait.execution_id),
            "node_id": wait.node_id,
            "port": port,
        }
        block = self.block_of(wait)
        # Without its block (removed from the registry) only sizes are kept, nothing as is.
        summary = (
            block.history_output(output) if block is not None else summarize(output, frozenset())
        )
        execution_id = await self._waits.resolve(wait.id, port, output, summary)
        if execution_id is None:
            return  # resolved by another instance or by the other event
        logger.info("Wait resolved, run queued.", extra={"context": context})
        try:
            await self._runs.publish(RunMessage(execution_id=execution_id))
        except Exception as error:  # boundary: the run stays queued, the reconcile republishes it
            logger.warning(
                "Run task is not published, it stays queued.",
                extra={"context": {**context, "error": repr(error)}},
            )
