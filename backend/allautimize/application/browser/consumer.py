"""Subscriber of ``browser.tasks``: a scenario in, its result back (request–reply)."""

from typing import Any

from dishka_faststream import FromDishka
from faststream.rabbit import RabbitRouter

from allautimize.application.browser.runner import ScenarioRunner
from allautimize.application.models.messages.browser import BrowserReply, BrowserTask
from allautimize.application.repositories.rabbitmq.topology import BROWSER_QUEUE
from allautimize.core.logger import get_logger

__all__ = ["router"]

logger = get_logger(__name__)

router = RabbitRouter()


@router.subscriber(BROWSER_QUEUE)
async def on_task(task: BrowserTask, runner: FromDishka[ScenarioRunner]) -> dict[str, Any]:
    """Run a scenario and answer the executor that waits for it.

    A failed step is a normal answer. If Chromium itself failed, the answer says so
    (``crashed``): the executor tries the block again.

    Args:
        task: The scenario.
        runner: Runner of scenarios.

    Returns:
        ``BrowserReply`` as JSON.
    """
    context = {"execution_id": str(task.execution_id), "node_id": task.node_id}
    try:
        reply = await runner.run(task)
    except Exception:  # boundary: log and tell the executor to try again
        logger.exception("Browser scenario crashed.", extra={"context": context})
        reply = BrowserReply(ok=False, crashed=True)
    return reply.model_dump(mode="json")
