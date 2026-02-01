# app/messaging/manager.py
"""
Message broker connection manager singleton.
"""

from typing import Optional

from app.core.custom_logger import get_logger
from app.messaging.base import Message, MessagePublisher
from app.messaging.factory import create_publisher

logger = get_logger(__name__)


class MessageBrokerManager:
    """
    Singleton manager for message broker connections.

    Provides a simple interface for connecting, disconnecting, and publishing
    messages throughout the application.
    """

    _instance: Optional["MessageBrokerManager"] = None
    _publisher: Optional[MessagePublisher] = None
    _connected: bool = False

    def __new__(cls) -> "MessageBrokerManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def connect(self) -> None:
        """Initialize and connect the message publisher."""
        if self._connected:
            logger.warning("Message broker already connected")
            return

        try:
            self._publisher = create_publisher()
            await self._publisher.connect()
            self._connected = True
            logger.info("Message broker manager connected")
        except Exception as e:
            logger.error(f"Failed to connect message broker: {e}")
            raise

    async def disconnect(self) -> None:
        """Disconnect the message publisher."""
        if not self._connected or not self._publisher:
            return

        try:
            await self._publisher.disconnect()
            self._connected = False
            self._publisher = None
            logger.info("Message broker manager disconnected")
        except Exception as e:
            logger.error(f"Error disconnecting message broker: {e}")

    async def publish(self, message: Message) -> bool:
        """
        Publish a message to the configured brokers.

        Args:
            message: The message to publish

        Returns:
            True if published successfully, False otherwise
        """
        if not self._publisher:
            logger.warning("No publisher configured, message not sent")
            return False

        return await self._publisher.publish(message)

    async def health_check(self) -> bool:
        """
        Check the health of message broker connections.

        Returns:
            True if all brokers are healthy, False otherwise
        """
        if not self._publisher:
            return True

        return await self._publisher.health_check()

    @property
    def is_connected(self) -> bool:
        """Check if the manager is connected."""
        return self._connected


# Global singleton instance for easy imports
message_broker = MessageBrokerManager()
