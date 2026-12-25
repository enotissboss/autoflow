"""Publishers of the API: commands to the executor and tasks to run."""

from faststream.rabbit import RabbitBroker

from allautimize.application.models.messages.control import ControlMessage
from allautimize.application.models.messages.runs import RunMessage
from allautimize.application.repositories.rabbitmq.topology import (
    CONTROL_EXCHANGE,
    RUNS_EXCHANGE,
    RUNS_ROUTING_KEY,
    RabbitTopology,
)

__all__ = ["ControlPublisher", "RunPublisher"]

#: float: Timeout of one publish, seconds.
PUBLISH_TIMEOUT = 5.0


class ControlPublisher:
    """Events about automations to every executor instance (``autoflow.control``)."""

    def __init__(self, broker: RabbitBroker, topology: RabbitTopology) -> None:
        """Init publisher.

        Args:
            broker: Broker of the process.
            topology: Declares exchanges and queues before the first publish.
        """
        self._broker = broker
        self._topology = topology

    async def publish(self, message: ControlMessage) -> None:
        """Publish an event.

        ``mandatory=False``: with no executor running the event is dropped, and the
        reconcile of the executor reads the state from the database (stage 8).
        """
        await self._topology.ensure()
        await self._broker.publish(
            message.model_dump(mode="json"),
            exchange=CONTROL_EXCHANGE,
            mandatory=False,
            persist=True,
            correlation_id=message.request_id,
            timeout=PUBLISH_TIMEOUT,
        )


class RunPublisher:
    """Tasks to run queued executions (``autoflow.runs`` → queue ``runs``)."""

    def __init__(self, broker: RabbitBroker, topology: RabbitTopology) -> None:
        """Init publisher.

        Args:
            broker: Broker of the process.
            topology: Declares exchanges and queues before the first publish.
        """
        self._broker = broker
        self._topology = topology

    async def publish(self, message: RunMessage) -> None:
        """Publish a task. The ``runs`` queue is durable: the task waits for an executor."""
        await self._topology.ensure()
        await self._broker.publish(
            message.model_dump(mode="json"),
            exchange=RUNS_EXCHANGE,
            routing_key=RUNS_ROUTING_KEY,
            persist=True,
            correlation_id=message.request_id,
            timeout=PUBLISH_TIMEOUT,
        )
