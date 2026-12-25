"""RabbitMQ repository container module."""

from dishka import Provider, Scope, provide

from allautimize.application.repositories.rabbitmq.publishers import ControlPublisher, RunPublisher
from allautimize.application.repositories.rabbitmq.topology import RabbitTopology

__all__ = ["RabbitMQRepositoryProvider"]


class RabbitMQRepositoryProvider(Provider):
    """RabbitMQ repository provider: one topology guard and publishers per process."""

    topology = provide(RabbitTopology, scope=Scope.APP)
    control_publisher = provide(ControlPublisher, scope=Scope.APP)
    run_publisher = provide(RunPublisher, scope=Scope.APP)
    # TODO: этап 10 — отложенные повторы через TTL + DLX вместо TaskSender (x-delayed-message).
