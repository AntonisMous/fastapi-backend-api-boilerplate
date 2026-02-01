# app/messaging/factory.py
"""
Publisher factory and composite publisher implementation.
"""

from typing import List, Optional

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings
from app.messaging.base import Message, MessagePublisher, NullPublisher

logger = get_logger(__name__)
settings = get_settings()


class CompositePublisher(MessagePublisher):
    """
    Composite publisher that publishes to multiple brokers.

    Implements the Composite Pattern to allow publishing to RabbitMQ and Kafka
    simultaneously.
    """

    def __init__(self, publishers: Optional[List[MessagePublisher]] = None):
        self._publishers: List[MessagePublisher] = publishers or []

    def add_publisher(self, publisher: MessagePublisher) -> None:
        """Add a publisher to the composite."""
        self._publishers.append(publisher)

    async def connect(self) -> None:
        """Connect all publishers."""
        for publisher in self._publishers:
            try:
                await publisher.connect()
            except Exception as e:
                logger.error(f"Failed to connect publisher {type(publisher).__name__}: {e}")
                raise

    async def disconnect(self) -> None:
        """Disconnect all publishers."""
        for publisher in self._publishers:
            try:
                await publisher.disconnect()
            except Exception as e:
                logger.error(f"Error disconnecting publisher {type(publisher).__name__}: {e}")

    async def publish(self, message: Message) -> bool:
        """
        Publish message to all publishers.

        Returns True only if all publishers succeed.
        """
        if not self._publishers:
            return True

        results = []
        for publisher in self._publishers:
            try:
                result = await publisher.publish(message)
                results.append(result)
            except Exception as e:
                logger.error(f"Publisher {type(publisher).__name__} failed: {e}")
                results.append(False)

        return all(results)

    async def health_check(self) -> bool:
        """Check health of all publishers."""
        if not self._publishers:
            return True

        for publisher in self._publishers:
            if not await publisher.health_check():
                return False
        return True


def create_publisher() -> MessagePublisher:
    """
    Factory function to create the appropriate publisher based on configuration.

    Returns:
        A MessagePublisher instance (CompositePublisher if multiple brokers enabled,
        individual publisher if only one enabled, or NullPublisher if none enabled)
    """
    publishers: List[MessagePublisher] = []

    if settings.rabbitmq_enabled:
        from app.messaging.rabbitmq import RabbitMQPublisher
        logger.info("RabbitMQ publisher enabled")
        publishers.append(RabbitMQPublisher())

    if settings.kafka_enabled:
        from app.messaging.kafka import KafkaPublisher
        logger.info("Kafka publisher enabled")
        publishers.append(KafkaPublisher())

    if not publishers:
        logger.info("No message brokers enabled, using NullPublisher")
        return NullPublisher()

    if len(publishers) == 1:
        return publishers[0]

    logger.info(f"Multiple brokers enabled, using CompositePublisher with {len(publishers)} publishers")
    return CompositePublisher(publishers)
