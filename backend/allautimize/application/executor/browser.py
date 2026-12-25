"""Browser of «Действия на сайте» for the context of a run: the ``browser`` process via RabbitMQ.

The executor sends a scenario to the ``browser.tasks`` queue and waits for the answer
(request–reply). Chromium runs only in the ``browser`` process: a heavy or hanging page does
not take the executor down. The screenshots of the answer go to Redis for the rest of the run.
"""

import base64
import binascii
from uuid import UUID

from faststream.rabbit import RabbitBroker
from pydantic import ValidationError

from allautimize.application.blocks.base import FatalError, RetryableError
from allautimize.application.models.app.browser import BrowserOutcome, BrowserStep
from allautimize.application.models.messages.browser import BrowserReply, BrowserTask
from allautimize.application.repositories.rabbitmq.topology import BROWSER_QUEUE, RabbitTopology
from allautimize.application.repositories.redis.screenshots import ScreenshotStore
from allautimize.core.logger import get_logger
from allautimize.core.settings import settings

__all__ = ["BrowserClient", "BoundBrowser", "UNAVAILABLE"]

logger = get_logger(__name__)

#: str: Error when no ``browser`` process answered in time.
UNAVAILABLE = "Браузер сейчас недоступен, повторите позже"
#: float: How much longer than a scenario the executor waits: the queue and the start of a page.
_MARGIN = 10.0


class BrowserClient:
    """Sends scenarios to the ``browser`` processes and waits for their answers."""

    def __init__(self, broker: RabbitBroker, topology: RabbitTopology) -> None:
        """Init.

        Args:
            broker: Broker of the executor.
            topology: Declares the ``browser.tasks`` queue before the first task.
        """
        self._broker = broker
        self._topology = topology

    async def run(self, task: BrowserTask) -> BrowserReply:
        """Run a scenario in a ``browser`` process.

        Raises:
            RetryableError: No ``browser`` process is running or answered in time, Chromium
                failed, or the answer is broken.
        """
        timeout = settings.BROWSER.RUN_TIMEOUT + _MARGIN
        context = {"execution_id": str(task.execution_id), "node_id": task.node_id}
        try:
            await self._topology.ensure()
            # Declared again each time: the count of consumers is fresh, not of the first call.
            queue = await self._broker.declare_queue(BROWSER_QUEUE)
            if not (await queue.declare(timeout=5)).consumer_count:
                logger.warning("No browser process is running.", extra={"context": context})
                raise RetryableError(UNAVAILABLE)
            answer = await self._broker.request(
                task.model_dump(mode="json"),
                queue=BROWSER_QUEUE,
                timeout=timeout,
                expiration=int(timeout),
            )
            reply = BrowserReply.model_validate(await answer.decode())
        except TimeoutError as error:
            logger.warning("Browser did not answer.", extra={"context": context})
            raise RetryableError(UNAVAILABLE) from error
        except ValidationError as error:
            logger.error("Broken answer of the browser.", extra={"context": context})
            raise RetryableError(UNAVAILABLE) from error
        if reply.crashed:
            raise RetryableError("Браузер дал сбой, повторяю")
        return reply


class BoundBrowser:
    """Browser of one run: its screenshots are kept for the rest of the run."""

    def __init__(
        self, client: BrowserClient, shots: ScreenshotStore, execution_id: UUID, node_id: str
    ) -> None:
        """Init.

        Args:
            client: Scenarios in the ``browser`` processes.
            shots: Screenshots of runs.
            execution_id: The run.
            node_id: Node of the block.
        """
        self._client = client
        self._shots = shots
        self._execution_id = execution_id
        self._node_id = node_id

    async def run(self, steps: list[BrowserStep], error_screenshot: bool) -> BrowserOutcome:
        """See :meth:`BrowserRunner.run`."""
        reply = await self._client.run(
            BrowserTask(
                execution_id=self._execution_id,
                node_id=self._node_id,
                steps=steps,
                error_screenshot=error_screenshot,
            )
        )
        screenshots = [await self._keep(shot) for shot in reply.screenshots]
        error_shot = await self._keep(reply.error_screenshot) if reply.error_screenshot else ""
        return BrowserOutcome(
            ok=reply.ok,
            failed_step=reply.failed_step,
            error=reply.error,
            url=reply.url,
            title=reply.title,
            text=reply.text,
            screenshots=screenshots,
            error_screenshot=error_shot,
        )

    async def _keep(self, encoded: str) -> str:
        """Put a screenshot (base64) to Redis; its reference.

        Raises:
            FatalError: The screenshot is broken.
        """
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise FatalError("Браузер вернул повреждённый скриншот") from error
        return await self._shots.put(self._execution_id, data, settings.BROWSER.SHOT_TTL)
