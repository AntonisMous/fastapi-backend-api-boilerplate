# app/messaging/consumers/handlers.py
"""
Example message handlers for common events.

Register these handlers with a consumer to process incoming messages.
"""

from typing import Any, Dict

from app.core.custom_logger import get_logger
from app.messaging.consumers.base import ConsumedMessage
from app.messaging.consumers.manager import message_handler

logger = get_logger(__name__)


@message_handler("app.events.item.*")
async def handle_item_events(message: ConsumedMessage) -> bool:
    """
    Handle all item-related events.

    Processes item.created, item.updated, item.deleted events.
    """
    event_type = message.payload.get("event_type", message.topic)
    item_id = message.payload.get("item_id")

    logger.info(
        f"Received item event: {event_type}",
        extra={
            "event_type": event_type,
            "item_id": item_id,
            "tenant_id": message.tenant_id,
            "message_id": message.message_id,
        },
    )

    # Process based on event type
    if event_type == "item.created":
        await _handle_item_created(message.payload)
    elif event_type == "item.updated":
        await _handle_item_updated(message.payload)
    elif event_type == "item.deleted":
        await _handle_item_deleted(message.payload)
    elif event_type == "item.synced":
        await _handle_item_synced(message.payload)
    else:
        logger.warning(f"Unknown item event type: {event_type}")
        return False

    return True


async def _handle_item_created(payload: Dict[str, Any]) -> None:
    """Handle item.created event."""
    item_id = payload.get("item_id") or payload.get("id")
    item_name = payload.get("item_name") or payload.get("name")
    tenant_id = payload.get("tenant_id")

    logger.info(f"Processing item created: {item_id} - {item_name}")

    # Add your business logic here:
    # - Send notifications
    # - Update search indexes
    # - Sync to external systems
    # - Trigger workflows


async def _handle_item_updated(payload: Dict[str, Any]) -> None:
    """Handle item.updated event."""
    item_id = payload.get("item_id") or payload.get("id")

    logger.info(f"Processing item updated: {item_id}")

    # Add your business logic here


async def _handle_item_deleted(payload: Dict[str, Any]) -> None:
    """Handle item.deleted event."""
    item_id = payload.get("item_id") or payload.get("id")

    logger.info(f"Processing item deleted: {item_id}")

    # Add your business logic here:
    # - Clean up related resources
    # - Remove from search indexes
    # - Notify dependent systems


async def _handle_item_synced(payload: Dict[str, Any]) -> None:
    """Handle item.synced event."""
    item_id = payload.get("item_id")
    synced_at = payload.get("synced_at")

    logger.info(f"Processing item synced: {item_id} at {synced_at}")


@message_handler("app.events.user.*")
async def handle_user_events(message: ConsumedMessage) -> bool:
    """
    Handle all user-related events.
    """
    event_type = message.payload.get("event_type", message.topic)
    user_id = message.payload.get("user_id")

    logger.info(
        f"Received user event: {event_type}",
        extra={
            "event_type": event_type,
            "user_id": user_id,
            "message_id": message.message_id,
        },
    )

    if event_type == "user.created":
        # Send welcome email, set up defaults, etc.
        logger.info(f"User created: {user_id}")
    elif event_type == "user.updated":
        logger.info(f"User updated: {user_id}")
    elif event_type == "user.deleted":
        # Clean up user data, revoke tokens, etc.
        logger.info(f"User deleted: {user_id}")
    elif event_type == "user.login":
        # Update last login, log for security, etc.
        logger.info(f"User logged in: {user_id}")

    return True


@message_handler("app.events.task.*")
async def handle_task_events(message: ConsumedMessage) -> bool:
    """
    Handle task-related events.
    """
    event_type = message.payload.get("event_type", message.topic)
    task_id = message.payload.get("task_id")

    logger.info(
        f"Received task event: {event_type}",
        extra={
            "event_type": event_type,
            "task_id": task_id,
            "message_id": message.message_id,
        },
    )

    if event_type == "task.completed":
        # Trigger dependent workflows, send notifications
        logger.info(f"Task completed: {task_id}")
    elif event_type == "task.failed":
        # Alert on failure, trigger recovery
        logger.info(f"Task failed: {task_id}")

    return True


@message_handler("app.events.data.processed")
async def handle_data_processed(message: ConsumedMessage) -> bool:
    """
    Handle data.processed events from data sync tasks.
    """
    tenant_id = message.payload.get("tenant_id")
    processed_at = message.payload.get("processed_at")

    logger.info(
        f"Data processed for tenant {tenant_id} at {processed_at}",
        extra={"tenant_id": tenant_id, "message_id": message.message_id},
    )

    # Add your business logic here:
    # - Update dashboards
    # - Trigger reports
    # - Notify stakeholders

    return True


async def default_handler(message: ConsumedMessage) -> bool:
    """
    Default handler for messages that don't match any registered topic.

    Logs the message for debugging and returns True to acknowledge.
    """
    logger.warning(
        f"No handler for message topic: {message.topic}",
        extra={
            "topic": message.topic,
            "message_id": message.message_id,
            "payload_keys": list(message.payload.keys()) if message.payload else [],
        },
    )

    # Return True to acknowledge the message and prevent redelivery
    # Change to False if you want unhandled messages to be requeued
    return True


def register_all_handlers() -> None:
    """
    Explicitly register all handlers with the consumer manager.

    Call this during application startup to ensure handlers are registered.
    Note: Handlers decorated with @message_handler are registered automatically
    when this module is imported.
    """
    from app.messaging.consumers.manager import consumer_manager

    # Set default handler for unmatched messages
    consumer_manager.set_default_handler(default_handler)

    logger.info("All message handlers registered")
