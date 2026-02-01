# app/messaging/base.py
"""
Message broker base classes and interfaces.
"""

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Optional


@dataclass
class Message:
    """
    Represents a message to be published to a message broker.
    """
    topic: str
    payload: Dict[str, Any]
    message_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    correlation_id: Optional[str] = None
    tenant_id: Optional[int] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)
    headers: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert message to dictionary for serialization."""
        return {
            "message_id": self.message_id,
            "correlation_id": self.correlation_id,
            "tenant_id": self.tenant_id,
            "timestamp": self.timestamp.isoformat(),
            "topic": self.topic,
            "payload": self.payload,
            "headers": self.headers,
        }


class MessagePublisher(ABC):
    """
    Abstract base class for message publishers.

    Implements the Strategy Pattern for different message broker implementations.
    """

    @abstractmethod
    async def connect(self) -> None:
        """Establish connection to the message broker."""
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Close connection to the message broker."""
        pass

    @abstractmethod
    async def publish(self, message: Message) -> bool:
        """
        Publish a message to the broker.

        Args:
            message: The message to publish

        Returns:
            True if published successfully, False otherwise
        """
        pass

    @abstractmethod
    async def health_check(self) -> bool:
        """
        Check if the connection to the broker is healthy.

        Returns:
            True if healthy, False otherwise
        """
        pass


class NullPublisher(MessagePublisher):
    """
    No-op publisher implementation.

    Used when no message brokers are enabled.
    """

    async def connect(self) -> None:
        """No-op connect."""
        pass

    async def disconnect(self) -> None:
        """No-op disconnect."""
        pass

    async def publish(self, message: Message) -> bool:
        """No-op publish - always returns True."""
        return True

    async def health_check(self) -> bool:
        """No-op health check - always returns True."""
        return True
