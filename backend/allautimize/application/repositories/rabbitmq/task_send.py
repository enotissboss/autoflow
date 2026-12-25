"""Send message to processor rabbitmq repository."""

from faststream.rabbit import RabbitExchange
from faststream.rabbit.schemas.exchange import ExchangeType


from allautimize.application.repositories.rabbitmq.base_repository import (
    BaseRabbitMQRepository,
)

__all__ = ["TaskSender"]


class TaskSender(BaseRabbitMQRepository):
    """Event repository."""

    async def send_task(
        self, message, queue: str, delay_ms: int  # todo добавить типизацию
    ) -> None:
        """On notification publish message."""
        await self.publish(
            message=message,
            exchange=RabbitExchange(
                name=queue,
                type=ExchangeType.X_DELAYED_MESSAGE,
                durable=True,
                arguments={"x-delayed-type": "direct"},
            ),
            routing_key=queue,
            headers={"x-delay": delay_ms},
        )
