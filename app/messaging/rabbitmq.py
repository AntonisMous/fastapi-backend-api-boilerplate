# app/messaging/rabbitmq.py
"""
RabbitMQ message publisher implementation.
"""

import json
import time
from typing import Optional

import aio_pika
from aio_pika import ExchangeType

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings
from app.core.metrics import record_message_published
from app.messaging.base import Message, MessagePublisher

logger = get_logger(__name__)
settings = get_settings()


class RabbitMQPublisher(MessagePublisher):
    """
    RabbitMQ publisher using aio-pika for async AMQP communication.

    Publishes messages to a topic exchange with routing keys based on the message topic.
    """

    def __init__(
        self,
        url: Optional[str] = None,
        exchange_name: Optional[str] = None,
    ):
        self._url = url or settings.rabbitmq_url
        self._exchange_name = exchange_name or settings.rabbitmq_exchange
        self._connection: Optional[aio_pika.RobustConnection] = None
        self._channel: Optional[aio_pika.Channel] = None
        self._exchange: Optional[aio_pika.Exchange] = None

    async def connect(self) -> None:
        """Establish connection to RabbitMQ."""
        try:
            logger.info(f"Connecting to RabbitMQ...")
            self._connection = await aio_pika.connect_robust(self._url)
            self._channel = await self._connection.channel()

            # Declare topic exchange
            self._exchange = await self._channel.declare_exchange(
                self._exchange_name,
                ExchangeType.TOPIC,
                durable=True,
            )

            logger.info(f"Connected to RabbitMQ, exchange: {self._exchange_name}")
        except Exception as e:
            logger.error(f"Failed to connect to RabbitMQ: {e}")
            raise

    async def disconnect(self) -> None:
        """Close connection to RabbitMQ."""
        try:
            if self._channel:
                await self._channel.close()
            if self._connection:
                await self._connection.close()
            logger.info("Disconnected from RabbitMQ")
        except Exception as e:
            logger.error(f"Error disconnecting from RabbitMQ: {e}")

    async def publish(self, message: Message) -> bool:
        """
        Publish a message to RabbitMQ.

        The message topic is used as the routing key for the topic exchange.
        """
        if not self._exchange:
            logger.error("RabbitMQ exchange not initialized")
            return False

        start_time = time.time()

        try:
            # Build headers
            headers = {
                **message.headers,
                "message_id": message.message_id,
                "timestamp": message.timestamp.isoformat(),
            }

            if message.correlation_id:
                headers["correlation_id"] = message.correlation_id

            if message.tenant_id is not None:
                headers["tenant_id"] = str(message.tenant_id)

            # Create AMQP message
            amqp_message = aio_pika.Message(
                body=json.dumps(message.to_dict()).encode(),
                content_type="application/json",
                headers=headers,
                message_id=message.message_id,
                correlation_id=message.correlation_id,
            )

            # Use topic as routing key (e.g., "app.events.item.created")
            routing_key = message.topic.replace("/", ".")

            await self._exchange.publish(
                amqp_message,
                routing_key=routing_key,
            )

            # Record metrics
            duration = time.time() - start_time
            record_message_published("rabbitmq", message.topic, duration)

            logger.debug(f"Published message to RabbitMQ: {routing_key}")
            return True

        except Exception as e:
            logger.error(f"Failed to publish to RabbitMQ: {e}")
            return False

    async def health_check(self) -> bool:
        """Check RabbitMQ connection health."""
        try:
            if self._connection and not self._connection.is_closed:
                return True
            return False
        except Exception:
            return False
