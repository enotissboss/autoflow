"""Subscriber of the control queue: an automation was switched on, to a new version, or off."""

from dishka_faststream import FromDishka
from faststream import AckPolicy
from faststream.rabbit import RabbitRouter

from allautimize.application.executor.trigger_manager import TriggerManager
from allautimize.application.models.messages.control import ControlMessage
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.rabbitmq.topology import CONTROL_EXCHANGE, control_queue
from allautimize.core.logger import get_logger

__all__ = ["create_router"]

logger = get_logger(__name__)


def create_router(instance_id: str) -> RabbitRouter:
    """Router with the subscriber of the queue of this executor instance.

    Args:
        instance_id: Id of the executor process: every instance gets every event.
    """
    router = RabbitRouter()

    # The database is the source of truth: the event only says «look again». So an event
    # and its reverse in the wrong order end in the right state. A rejected event (the
    # database is down) is fixed by the next reconcile.
    @router.subscriber(
        control_queue(instance_id), CONTROL_EXCHANGE, ack_policy=AckPolicy.REJECT_ON_ERROR
    )
    async def on_control(
        message: ControlMessage,
        automations: FromDishka[AutomationRepository],
        manager: FromDishka[TriggerManager],
    ) -> None:
        """Re-read the automation and switch its trigger on or off.

        Args:
            message: Event about the automation.
            automations: Automations repository.
            manager: Index of the triggers of the process.
        """
        context = {
            "automation_id": str(message.automation_id),
            # BaseModel keeps enum values (use_enum_values): ``event`` is already a str.
            "event": str(message.event),
            "request_id": message.request_id,
        }
        try:
            active = await automations.get_active(message.automation_id)
        except Exception:  # boundary: log and reject, the reconcile fixes the index
            logger.exception("Control event failed.", extra={"context": context})
            raise
        if active is None:
            manager.deactivate(message.automation_id)
        else:
            manager.activate(active)

    return router
