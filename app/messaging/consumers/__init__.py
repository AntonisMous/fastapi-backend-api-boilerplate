# app/messaging/consumers/__init__.py
"""
Message consumers for RabbitMQ and Kafka.

This module provides consumers that listen to message brokers and process
incoming messages using registered handlers.
"""

from app.messaging.consumers.base import (
    MessageConsumer,
    MessageHandler,
    ConsumedMessage,
)
from app.messaging.consumers.manager import (
    ConsumerManager,
    consumer_manager,
)

__all__ = [
    "MessageConsumer",
    "MessageHandler",
    "ConsumedMessage",
    "ConsumerManager",
    "consumer_manager",
]
