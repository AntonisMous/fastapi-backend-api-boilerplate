# app/messaging/consumers/base.py
"""
Base classes for message consumers.
"""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Optional

from app.core.custom_logger import get_logger

logger = get_logger(__name__)

# Type alias for message handler functions
MessageHandler = Callable[["ConsumedMessage"], Awaitable[bool]]


@dataclass
class ConsumedMessage:
    """
    Represents a message consumed from a message broker.
    """
    topic: str
    payload: Dict[str, Any]
    message_id: str
    correlation_id: Optional[str] = None
    tenant_id: Optional[int] = None
    timestamp: Optional[datetime] = None
    headers: Dict[str, str] = field(default_factory=dict)
    raw_body: Optional[bytes] = None

    # Broker-specific metadata
    partition: Optional[int] = None  # Kafka partition
    offset: Optional[int] = None  # Kafka offset
    delivery_tag: Optional[int] = None  # RabbitMQ delivery tag

    @classmethod
    def from_dict(cls, data: Dict[str, Any], **kwargs) -> "ConsumedMessage":
        """Create a ConsumedMessage from a dictionary."""
        timestamp = data.get("timestamp")
        if timestamp and isinstance(timestamp, str):
            try:
                timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            except ValueError:
                timestamp = None

        return cls(
            topic=data.get("topic", kwargs.get("topic", "")),
            payload=data.get("payload", data),
            message_id=data.get("message_id", ""),
            correlation_id=data.get("correlation_id"),
            tenant_id=data.get("tenant_id"),
            timestamp=timestamp,
            headers=data.get("headers", {}),
            **kwargs,
        )


class MessageConsumer(ABC):
    """
    Abstract base class for message consumers.

    Provides a framework for consuming messages from a broker and
    dispatching them to registered handlers.
    """

    def __init__(self, name: str = "consumer"):
        self.name = name
        self._handlers: Dict[str, List[MessageHandler]] = {}
        self._default_handler: Optional[MessageHandler] = None
        self._running = False
        self._task: Optional[asyncio.Task] = None

    def register_handler(
        self,
        topic: str,
        handler: MessageHandler,
    ) -> None:
        """
        Register a handler for a specific topic/routing key.

        Args:
            topic: The topic pattern to handle (supports wildcards)
            handler: Async function to handle messages
        """
        if topic not in self._handlers:
            self._handlers[topic] = []
        self._handlers[topic].append(handler)
        logger.info(f"Registered handler for topic '{topic}'")

    def set_default_handler(self, handler: MessageHandler) -> None:
        """
        Set a default handler for messages that don't match any registered topic.

        Args:
            handler: Async function to handle unmatched messages
        """
        self._default_handler = handler
        logger.info("Set default message handler")

    def get_handlers(self, topic: str) -> List[MessageHandler]:
        """
        Get all handlers for a topic.

        Supports simple wildcard matching:
        - "events.*" matches "events.item.created"
        - "events.item.*" matches "events.item.created"

        Args:
            topic: The message topic

        Returns:
            List of matching handlers
        """
        handlers = []

        for pattern, pattern_handlers in self._handlers.items():
            if self._matches_pattern(pattern, topic):
                handlers.extend(pattern_handlers)

        return handlers

    @staticmethod
    def _matches_pattern(pattern: str, topic: str) -> bool:
        """Check if a topic matches a pattern (supports * wildcard)."""
        if pattern == topic:
            return True

        if "*" in pattern:
            # Split by wildcard
            parts = pattern.split("*")
            if len(parts) == 2:
                prefix, suffix = parts
                return topic.startswith(prefix) and topic.endswith(suffix)

        return False

    async def dispatch_message(self, message: ConsumedMessage) -> bool:
        """
        Dispatch a message to appropriate handlers.

        Args:
            message: The consumed message

        Returns:
            True if at least one handler processed successfully
        """
        handlers = self.get_handlers(message.topic)

        if not handlers and self._default_handler:
            handlers = [self._default_handler]

        if not handlers:
            logger.warning(f"No handler for topic '{message.topic}'")
            return False

        success = False
        for handler in handlers:
            try:
                result = await handler(message)
                if result:
                    success = True
            except Exception as e:
                logger.error(
                    f"Error in handler for topic '{message.topic}': {e}",
                    exc_info=True,
                )

        return success

    @abstractmethod
    async def connect(self) -> None:
        """Connect to the message broker."""
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from the message broker."""
        pass

    @abstractmethod
    async def subscribe(self, topics: List[str]) -> None:
        """Subscribe to topics."""
        pass

    @abstractmethod
    async def _consume_loop(self) -> None:
        """Main consumption loop - implemented by subclasses."""
        pass

    async def start(self) -> None:
        """Start consuming messages."""
        if self._running:
            logger.warning(f"Consumer '{self.name}' is already running")
            return

        await self.connect()
        self._running = True
        self._task = asyncio.create_task(self._consume_loop())
        logger.info(f"Consumer '{self.name}' started")

    async def stop(self) -> None:
        """Stop consuming messages."""
        self._running = False

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        await self.disconnect()
        logger.info(f"Consumer '{self.name}' stopped")

    @property
    def is_running(self) -> bool:
        """Check if the consumer is running."""
        return self._running


class NullConsumer(MessageConsumer):
    """No-op consumer for when no message brokers are enabled."""

    async def connect(self) -> None:
        """No-op connect."""
        pass

    async def disconnect(self) -> None:
        """No-op disconnect."""
        pass

    async def subscribe(self, topics: List[str]) -> None:
        """No-op subscribe."""
        pass

    async def _consume_loop(self) -> None:
        """No-op consume loop - just sleeps."""
        while self._running:
            await asyncio.sleep(1)
