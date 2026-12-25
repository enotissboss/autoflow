"""Subscriber of the ``runs`` queue: tasks to run queued runs."""

from dishka_faststream import FromDishka
from faststream import AckPolicy
from faststream.rabbit import RabbitRouter

from allautimize.application.executor.engine import Engine
from allautimize.application.models.messages.runs import RunMessage
from allautimize.application.repositories.rabbitmq.topology import RUNS_EXCHANGE, RUNS_QUEUE
from allautimize.core.logger import get_logger

__all__ = ["router"]

logger = get_logger(__name__)

router = RabbitRouter()


# The engine saves every error of a run itself. An error here is an error of the
# infrastructure (the database is down): the task is rejected, the run stays
# ``queued``/``running`` until the reconcile (stages 8, 10). A crash of the process does not
# lose the task: it is not acknowledged and RabbitMQ delivers it again.
@router.subscriber(RUNS_QUEUE, RUNS_EXCHANGE, ack_policy=AckPolicy.REJECT_ON_ERROR)
async def on_run(message: RunMessage, engine: FromDishka[Engine]) -> None:
    """Run a queued run.

    Args:
        message: Task with the id of the run.
        engine: Engine of the task.
    """
    context = {"execution_id": str(message.execution_id), "request_id": message.request_id}
    try:
        await engine.execute(message.execution_id)
    except Exception:  # boundary: log and reject the task, see above
        logger.exception("Run task failed.", extra={"context": context})
        raise
