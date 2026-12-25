"""Background loop of the executor: one iteration every ``interval`` seconds."""

import asyncio
import contextlib
from abc import ABC, abstractmethod
from typing import ClassVar

from dishka import AsyncContainer

from allautimize.core.logger import get_logger

__all__ = ["BaseWorker"]

logger = get_logger(__name__)


class BaseWorker(ABC):
    """Worker: a loop in its own task (``Scope.APP``, an entry point of the logic, Р1).

    Every iteration opens ``async with container() as request:`` and takes the
    repositories of the iteration from it. An error of an iteration is logged and the loop
    goes on (the ``except Exception`` boundary).

    Attributes:
        name: Name of the worker in logs.
        interval: Pause between iterations, seconds.
    """

    name: ClassVar[str]
    interval: ClassVar[float]

    def __init__(self, container: AsyncContainer) -> None:
        """Init.

        Args:
            container: Container of the process: a request container per iteration.
        """
        self._container = container
        self._task: asyncio.Task[None] | None = None
        self._stopping = asyncio.Event()

    async def start(self) -> None:
        """Start the loop in the background."""
        self._stopping.clear()
        self._task = asyncio.create_task(self._loop(), name=f"worker:{self.name}")
        logger.info("Worker started.", extra={"context": {"worker": self.name}})

    async def stop(self) -> None:
        """Stop the loop and wait for it."""
        self._stopping.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        await self.on_stop()
        logger.info("Worker stopped.", extra={"context": {"worker": self.name}})

    async def on_stop(self) -> None:
        """Free what the worker holds (locks) after the loop stopped."""

    @abstractmethod
    async def iteration(self, request: AsyncContainer) -> None:
        """One pass of the worker.

        Args:
            request: Container of the iteration.
        """

    async def _loop(self) -> None:
        while not self._stopping.is_set():
            try:
                async with self._container() as request:
                    await self.iteration(request)
            except asyncio.CancelledError:
                raise
            except Exception:  # boundary: the loop must live on
                logger.exception(
                    "Worker iteration failed.", extra={"context": {"worker": self.name}}
                )
            await self.pause(self.interval)

    async def pause(self, seconds: float) -> None:
        """Sleep, waking up at once when the worker stops."""
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._stopping.wait(), seconds)
