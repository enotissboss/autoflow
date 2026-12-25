import json
import uuid
from abc import ABC
from typing import Any, Dict, Generic, Optional, TypeVar

import aio_pika
from faststream.rabbit import RabbitBroker, RabbitExchange

from allautimize.core.logger import get_logger

T = TypeVar("T")


class BaseRabbitMQRepository(ABC, Generic[T]):
    """Base repository for RabbitMQ operations using FastStream."""

    def __init__(self, broker: RabbitBroker):
        self.broker = broker
        self.logger = get_logger(self.__class__.__name__)

    async def publish(
        self,
        message: T,
        routing_key: str,
        exchange: Optional[RabbitExchange] = None,
        headers: Optional[Dict[str, Any]] = None,
    ) -> T:
        """Publish message with manual JSON serialization."""
        try:
            # Ensure event_id exists on model-like messages
            if hasattr(message, "event_id") and not getattr(message, "event_id", None):
                try:
                    message.event_id = uuid.uuid4()
                except Exception:
                    pass

            # Convert message to a serializable dict
            if hasattr(message, "to_dict"):
                message_dict = (
                    message.to_dict(to_json=True)
                    if "to_json" in str(message.to_dict.__code__.co_varnames)
                    else message.to_dict()
                )
            else:
                message_dict = message

            # Ensure event_id exists on dict-like messages as well
            if isinstance(message_dict, dict) and "event_id" not in message_dict:
                message_dict["event_id"] = uuid.uuid4()

            # Convert to JSON string and back to ensure it's serializable
            json_string = json.dumps(message_dict, default=str)

            serialized_message = aio_pika.Message(
                body=json_string.encode("utf-8"), headers=headers or {}
            )
            if exchange:
                broker_exchange = await self.broker.declare_exchange(exchange=exchange)
                await broker_exchange.publish(message=serialized_message, routing_key=routing_key)
            else:
                await self.broker.publish(
                    message=serialized_message, routing_key=routing_key, exchange=exchange
                )

            return message

        except Exception as e:
            self.logger.exception(f"Failed to publish message: {e}")
            raise
