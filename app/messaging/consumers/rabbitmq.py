# app/messaging/consumers/rabbitmq.py
"""
RabbitMQ message consumer implementation.
"""

import asyncio
import json
from typing import List, Optional

import aio_pika
from aio_pika import ExchangeType, IncomingMessage
from aio_pika.abc import AbstractChannel, AbstractConnection, AbstractQueue

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings
from app.messaging.consumers.base import ConsumedMessage, MessageConsumer

logger = get_logger(__name__)


class RabbitMQConsumer(MessageConsumer):
    """
    RabbitMQ consumer using aio-pika.

    Subscribes to topics via a topic exchange and routing keys.
    """

    def __init__(
        self,
        name: str = "rabbitmq_consumer",
        queue_name: Optional[str] = None,
        exchange_name: Optional[str] = None,
        prefetch_count: int = 10,
    ):
        super().__init__(name)
        settings = get_settings()

        self._url = settings.rabbitmq_url
        self._exchange_name = exchange_name or settings.rabbitmq_exchange
        self._queue_name = queue_name or f"{name}_queue"
        self._prefetch_count = prefetch_count

        self._connection: Optional[AbstractConnection] = None
        self._channel: Optional[AbstractChannel] = None
        self._queue: Optional[AbstractQueue] = None
        self._subscribed_topics: List[str] = []

    async def connect(self) -> None:
        """Connect to RabbitMQ."""
        try:
            self._connection = await aio_pika.connect_robust(self._url)
            self._channel = await self._connection.channel()
            await self._channel.set_qos(prefetch_count=self._prefetch_count)

            # Declare the exchange
            self._exchange = await self._channel.declare_exchange(
                self._exchange_name,
                ExchangeType.TOPIC,
                durable=True,
            )

            # Declare the queue
            self._queue = await self._channel.declare_queue(
                self._queue_name,
                durable=True,
                auto_delete=False,
            )

            logger.info(f"RabbitMQ consumer '{self.name}' connected")

        except Exception as e:
            logger.error(f"Failed to connect RabbitMQ consumer: {e}")
            raise

    async def disconnect(self) -> None:
        """Disconnect from RabbitMQ."""
        if self._connection:
            await self._connection.close()
            self._connection = None
            self._channel = None
            self._queue = None
        logger.info(f"RabbitMQ consumer '{self.name}' disconnected")

    async def subscribe(self, topics: List[str]) -> None:
        """
        Subscribe to topics (routing keys).

        Args:
            topics: List of routing key patterns (supports # and * wildcards)
        """
        if not self._queue:
            raise RuntimeError("Consumer not connected")

        for topic in topics:
            # Convert dots to RabbitMQ routing key format
            routing_key = topic.replace(".", ".")  # Keep as-is for topic exchange
            await self._queue.bind(self._exchange, routing_key=routing_key)
            self._subscribed_topics.append(topic)
            logger.info(f"Subscribed to topic '{topic}'")

    async def _consume_loop(self) -> None:
        """Main consumption loop."""
        if not self._queue:
            raise RuntimeError("Consumer not connected")

        logger.info(f"Starting consumption loop for '{self.name}'")

        async with self._queue.iterator() as queue_iter:
            async for message in queue_iter:
                if not self._running:
                    break

                try:
                    await self._process_message(message)
                except Exception as e:
                    logger.error(f"Error processing message: {e}", exc_info=True)

    async def _process_message(self, message: IncomingMessage) -> None:
        """Process a single message."""
        try:
            # Parse message body
            body = message.body.decode("utf-8")
            data = json.loads(body)

            # Create ConsumedMessage
            consumed = ConsumedMessage.from_dict(
                data,
                topic=message.routing_key or "",
                raw_body=message.body,
                delivery_tag=message.delivery_tag,
            )

            # Add headers from message
            if message.headers:
                consumed.headers.update({
                    k: str(v) for k, v in message.headers.items()
                })

            # Dispatch to handlers
            success = await self.dispatch_message(consumed)

            if success:
                await message.ack()
            else:
                # Requeue message if no handler processed it successfully
                await message.nack(requeue=True)

        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in message: {e}")
            await message.reject(requeue=False)

        except Exception as e:
            logger.error(f"Error processing message: {e}", exc_info=True)
            # Requeue on unexpected errors
            await message.nack(requeue=True)

    async def _publish_dead_letter(
        self,
        message: IncomingMessage,
        error: str,
    ) -> None:
        """Publish failed message to dead letter exchange."""
        if not self._channel:
            return

        try:
            dlx_exchange = await self._channel.declare_exchange(
                f"{self._exchange_name}.dlx",
                ExchangeType.TOPIC,
                durable=True,
            )

            await dlx_exchange.publish(
                aio_pika.Message(
                    body=message.body,
                    headers={
                        **(message.headers or {}),
                        "x-death-reason": error,
                        "x-original-routing-key": message.routing_key,
                    },
                ),
                routing_key=f"dead.{message.routing_key}",
            )

            logger.info(f"Published to dead letter exchange: {message.routing_key}")

        except Exception as e:
            logger.error(f"Failed to publish to DLX: {e}")
