"""Topology of RabbitMQ in one place.

=================  ==========================  =========================================
Object             Type                        Purpose
=================  ==========================  =========================================
autoflow.control   exchange fanout             events about automations
autoflow.runs      exchange direct             tasks to run
runs               quorum queue, durable       one queue, competing executor consumers
control.<id>       queue exclusive, auto-del   events for one executor instance
browser.tasks      queue durable               scenarios of «Действия на сайте» (request–reply)
=================  ==========================  =========================================

Declared by the API (before the first publish) and by the executor (on start);
declaring is idempotent. In the API and the login bot the broker is also connected here:
without RabbitMQ the rest of the API works, only publishing fails.
"""

import asyncio

from faststream.rabbit import ExchangeType, QueueType, RabbitBroker, RabbitExchange, RabbitQueue

__all__ = [
    "CONTROL_EXCHANGE",
    "RUNS_EXCHANGE",
    "RUNS_QUEUE",
    "RUNS_ROUTING_KEY",
    "BROWSER_QUEUE",
    "control_queue",
    "declare_topology",
    "RabbitTopology",
]

#: RabbitExchange: Events about automations; every executor instance has its own queue.
CONTROL_EXCHANGE = RabbitExchange("autoflow.control", type=ExchangeType.FANOUT, durable=True)
#: RabbitExchange: Tasks to run automations.
RUNS_EXCHANGE = RabbitExchange("autoflow.runs", type=ExchangeType.DIRECT, durable=True)
#: float: Timeout of connecting and declaring, seconds.
CONNECT_TIMEOUT = 5.0

#: str: Routing key of the ``runs`` queue.
RUNS_ROUTING_KEY = "runs"
#: RabbitQueue: Common queue of runs.
RUNS_QUEUE = RabbitQueue(
    "runs", queue_type=QueueType.QUORUM, durable=True, routing_key=RUNS_ROUTING_KEY
)
#: RabbitQueue: Scenarios of «Действия на сайте» for the ``browser`` processes (default exchange).
#: A task expires with the wait of its executor: a late browser does not run a stale scenario.
BROWSER_QUEUE = RabbitQueue("browser.tasks", durable=True)
# TODO: этап 10 — runs.retry.* (TTL + DLX), runs.dead и x-delivery-limit. Аргументы уже
#  объявленной очереди поменять нельзя: задать их политикой RabbitMQ или пересоздать очередь.


def control_queue(instance_id: str) -> RabbitQueue:
    """Queue of one executor instance on the fanout ``autoflow.control``.

    Exclusive and auto-delete: it lives while the instance is connected. Events sent while
    no instance is up are lost; the reconcile from the database covers them.

    Args:
        instance_id: Id of the executor process.
    """
    return RabbitQueue(f"control.{instance_id}", exclusive=True, auto_delete=True, durable=False)


async def declare_topology(broker: RabbitBroker) -> None:
    """Declare exchanges, the ``runs`` queue and its binding, the ``browser.tasks`` queue.

    Args:
        broker: Connected broker.
    """
    await broker.declare_exchange(CONTROL_EXCHANGE)
    runs_exchange = await broker.declare_exchange(RUNS_EXCHANGE)
    runs_queue = await broker.declare_queue(RUNS_QUEUE)
    await runs_queue.bind(runs_exchange, routing_key=RUNS_ROUTING_KEY)
    await broker.declare_queue(BROWSER_QUEUE)


class RabbitTopology:
    """Connects the broker and declares the topology once per process, before the first publish.

    A failed attempt is not remembered: the next publish tries again.
    """

    def __init__(self, broker: RabbitBroker) -> None:
        """Init.

        Args:
            broker: Broker of the process.
        """
        self._broker = broker
        self._declared = False
        self._lock = asyncio.Lock()

    async def ensure(self) -> None:
        """Connect the broker and declare the topology if this process has not done it yet.

        Raises:
            TimeoutError: RabbitMQ did not answer in ``CONNECT_TIMEOUT``.
        """
        if self._declared:
            return
        async with self._lock:
            if not self._declared:
                # The executor broker is already connected by FastStream: connect() is a no-op.
                await asyncio.wait_for(self._connect_and_declare(), CONNECT_TIMEOUT)
                self._declared = True

    async def _connect_and_declare(self) -> None:
        await self._broker.connect()
        await declare_topology(self._broker)
