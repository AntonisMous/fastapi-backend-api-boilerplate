# app/messaging/__init__.py
"""
Message broker abstraction layer.

Provides a unified interface for publishing and consuming messages
with RabbitMQ and/or Kafka.
"""

from app.messaging.base import Message, MessagePublisher
from app.messaging.factory import create_publisher, CompositePublisher
from app.messaging.manager import message_broker, MessageBrokerManager
from app.messaging.consumers import (
    MessageConsumer,
    MessageHandler,
    ConsumedMessage,
    ConsumerManager,
    consumer_manager,
)
from app.messaging.consumers.manager import message_handler

__all__ = [
    # Publisher exports
    "Message",
    "MessagePublisher",
    "create_publisher",
    "CompositePublisher",
    "message_broker",
    "MessageBrokerManager",
    # Consumer exports
    "MessageConsumer",
    "MessageHandler",
    "ConsumedMessage",
    "ConsumerManager",
    "consumer_manager",
    "message_handler",
]
