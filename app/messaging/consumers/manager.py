# app/messaging/consumers/manager.py
"""
Consumer manager for coordinating multiple message consumers.
"""

import asyncio
from typing import Callable, Dict, List, Optional

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings
from app.messaging.consumers.base import (
    ConsumedMessage,
    MessageConsumer,
    MessageHandler,
    NullConsumer,
)

logger = get_logger(__name__)


class ConsumerManager:
    """
    Manages multiple message consumers and their handlers.

    Provides a central place to register handlers and manage consumer lifecycle.
    """

    _instance: Optional["ConsumerManager"] = None

    def __new__(cls) -> "ConsumerManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._consumers: Dict[str, MessageConsumer] = {}
        self._handlers: Dict[str, List[MessageHandler]] = {}
        self._default_handler: Optional[MessageHandler] = None
        self._running = False
        self._initialized = True

    def create_consumer(
        self,
        name: str,
        consumer_type: str = "auto",
        **kwargs,
    ) -> MessageConsumer:
        """
        Create and register a consumer.

        Args:
            name: Unique consumer name
            consumer_type: "rabbitmq", "kafka", or "auto" (based on settings)
            **kwargs: Additional consumer configuration

        Returns:
            The created consumer
        """
        settings = get_settings()

        if consumer_type == "auto":
            if settings.rabbitmq_enabled:
                consumer_type = "rabbitmq"
            elif settings.kafka_enabled:
                consumer_type = "kafka"
            else:
                consumer_type = "null"

        if consumer_type == "rabbitmq":
            from app.messaging.consumers.rabbitmq import RabbitMQConsumer
            consumer = RabbitMQConsumer(name=name, **kwargs)
        elif consumer_type == "kafka":
            from app.messaging.consumers.kafka import KafkaConsumer
            consumer = KafkaConsumer(name=name, **kwargs)
        else:
            consumer = NullConsumer(name=name)

        self._consumers[name] = consumer
        logger.info(f"Created {consumer_type} consumer: {name}")

        return consumer

    def get_consumer(self, name: str) -> Optional[MessageConsumer]:
        """Get a consumer by name."""
        return self._consumers.get(name)

    def register_handler(
        self,
        topic: str,
        handler: MessageHandler,
        consumer_name: Optional[str] = None,
    ) -> None:
        """
        Register a handler for a topic.

        If consumer_name is provided, registers with that specific consumer.
        Otherwise, stores for later assignment.

        Args:
            topic: Topic pattern to handle
            handler: Async handler function
            consumer_name: Optional specific consumer to register with
        """
        if consumer_name and consumer_name in self._consumers:
            self._consumers[consumer_name].register_handler(topic, handler)
        else:
            if topic not in self._handlers:
                self._handlers[topic] = []
            self._handlers[topic].append(handler)

        logger.info(f"Registered handler for topic '{topic}'")

    def set_default_handler(
        self,
        handler: MessageHandler,
        consumer_name: Optional[str] = None,
    ) -> None:
        """Set a default handler for unmatched messages."""
        if consumer_name and consumer_name in self._consumers:
            self._consumers[consumer_name].set_default_handler(handler)
        else:
            self._default_handler = handler

    async def start_consumer(
        self,
        name: str,
        topics: Optional[List[str]] = None,
    ) -> None:
        """
        Start a specific consumer.

        Args:
            name: Consumer name
            topics: Topics to subscribe to
        """
        consumer = self._consumers.get(name)
        if not consumer:
            raise ValueError(f"Consumer '{name}' not found")

        # Apply any globally registered handlers
        for topic, handlers in self._handlers.items():
            for handler in handlers:
                consumer.register_handler(topic, handler)

        if self._default_handler:
            consumer.set_default_handler(self._default_handler)

        # Subscribe to topics
        if topics:
            await consumer.connect()
            await consumer.subscribe(topics)

        # Start consuming
        await consumer.start()

    async def stop_consumer(self, name: str) -> None:
        """Stop a specific consumer."""
        consumer = self._consumers.get(name)
        if consumer:
            await consumer.stop()

    async def start_all(self, topics: Optional[Dict[str, List[str]]] = None) -> None:
        """
        Start all consumers.

        Args:
            topics: Dict mapping consumer name to list of topics
        """
        if self._running:
            logger.warning("Consumer manager already running")
            return

        topics = topics or {}
        self._running = True

        for name, consumer in self._consumers.items():
            consumer_topics = topics.get(name, [])
            await self.start_consumer(name, consumer_topics)

        logger.info(f"Started {len(self._consumers)} consumers")

    async def stop_all(self) -> None:
        """Stop all consumers."""
        for name in list(self._consumers.keys()):
            await self.stop_consumer(name)

        self._running = False
        logger.info("All consumers stopped")

    @property
    def is_running(self) -> bool:
        """Check if the manager is running."""
        return self._running

    @property
    def consumer_names(self) -> List[str]:
        """Get list of registered consumer names."""
        return list(self._consumers.keys())

    def get_status(self) -> Dict[str, dict]:
        """Get status of all consumers."""
        return {
            name: {
                "running": consumer.is_running,
                "handlers": len(consumer._handlers),
            }
            for name, consumer in self._consumers.items()
        }


# Global singleton instance
consumer_manager = ConsumerManager()


# Decorator for registering handlers
def message_handler(topic: str, consumer_name: Optional[str] = None):
    """
    Decorator to register a function as a message handler.

    Args:
        topic: Topic pattern to handle
        consumer_name: Optional specific consumer

    Example:
        @message_handler("events.item.created")
        async def handle_item_created(message: ConsumedMessage) -> bool:
            print(f"Item created: {message.payload}")
            return True
    """
    def decorator(func: MessageHandler) -> MessageHandler:
        consumer_manager.register_handler(topic, func, consumer_name)
        return func
    return decorator
