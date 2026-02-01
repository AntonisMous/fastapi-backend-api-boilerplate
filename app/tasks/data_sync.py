# app/tasks/data_sync.py
"""
Data synchronization tasks that stream events to message brokers.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from app.core.celery_app import celery_app
from app.core.custom_logger import get_logger
from app.tasks.base import logged_task

logger = get_logger(__name__)


@logged_task(
    celery_app,
    name="app.tasks.data_sync.sync_items_to_broker",
    max_retries=3,
    default_retry_delay=60,
)
async def sync_items_to_broker(
    self,
    tenant_id: int,
    item_ids: Optional[List[int]] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Synchronize items to message broker.

    Fetches items for a tenant and publishes them to enabled message brokers.
    Can sync all items or specific items by ID.

    Args:
        tenant_id: The tenant ID to sync items for
        item_ids: Optional list of specific item IDs to sync

    Returns:
        Dictionary with sync results
    """
    from app.features.items.model import Item
    from app.features.tenants.model import Tenant
    from app.messaging import message_broker, Message
    from app.core.settings_factory import get_settings

    settings = get_settings()

    logger.info(f"Starting item sync for tenant {tenant_id}")

    # Get tenant
    tenant = await Tenant.get_or_none(id=tenant_id)
    if not tenant:
        return {"error": f"Tenant {tenant_id} not found", "synced_count": 0}

    # Get items to sync
    if item_ids:
        items = await Item.filter(tenant_id=tenant_id, id__in=item_ids).all()
    else:
        items = await Item.filter(tenant_id=tenant_id).all()

    synced_count = 0
    errors = []

    # Only publish if brokers are enabled
    if not (settings.rabbitmq_enabled or settings.kafka_enabled):
        logger.info("No message brokers enabled, skipping sync")
        return {
            "tenant_id": tenant_id,
            "synced_count": 0,
            "total_items": len(items),
            "message": "No message brokers enabled",
        }

    for item in items:
        try:
            message = Message(
                topic="app.events.item.synced",
                payload={
                    "event_type": "item.synced",
                    "item_id": item.id,
                    "item_name": item.name,
                    "item_status": item.status,
                    "tenant_id": tenant_id,
                    "synced_at": datetime.utcnow().isoformat(),
                },
                tenant_id=tenant_id,
            )

            success = await message_broker.publish(message)
            if success:
                synced_count += 1
            else:
                errors.append(f"Failed to publish item {item.id}")

        except Exception as e:
            errors.append(f"Error syncing item {item.id}: {str(e)}")
            logger.error(f"Error syncing item {item.id}: {e}")

    logger.info(f"Synced {synced_count}/{len(items)} items for tenant {tenant_id}")

    return {
        "tenant_id": tenant_id,
        "synced_count": synced_count,
        "total_items": len(items),
        "errors": errors if errors else None,
        "sync_time": datetime.utcnow().isoformat(),
    }


@logged_task(
    celery_app,
    name="app.tasks.data_sync.process_and_stream",
    max_retries=3,
    default_retry_delay=60,
)
async def process_and_stream(
    self,
    tenant_id: int,
    data: Optional[Dict[str, Any]] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Process data and stream results to message brokers.

    Generic task for processing data and publishing results/events
    to enabled message brokers.

    Args:
        tenant_id: The tenant ID for context
        data: Optional data to process

    Returns:
        Dictionary with processing results
    """
    from app.messaging import message_broker, Message
    from app.core.settings_factory import get_settings

    settings = get_settings()

    logger.info(f"Processing data for tenant {tenant_id}")

    # Process the data (placeholder for actual processing logic)
    processed_data = {
        "tenant_id": tenant_id,
        "input_data": data,
        "processed_at": datetime.utcnow().isoformat(),
        "status": "processed",
    }

    # Publish to message brokers if enabled
    if settings.rabbitmq_enabled or settings.kafka_enabled:
        message = Message(
            topic="app.events.data.processed",
            payload={
                "event_type": "data.processed",
                **processed_data,
            },
            tenant_id=tenant_id,
        )

        success = await message_broker.publish(message)
        processed_data["published"] = success
        logger.info(f"Published processing result: {success}")
    else:
        processed_data["published"] = False
        processed_data["message"] = "No message brokers enabled"

    return processed_data


@logged_task(
    celery_app,
    name="app.tasks.data_sync.create_item_async",
    max_retries=3,
    default_retry_delay=30,
)
async def create_item_async(
    self,
    tenant_id: int,
    user_id: int,
    name: str,
    description: Optional[str] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Asynchronously create an item and publish an event.

    Creates an item in the database and publishes a creation event
    to enabled message brokers.

    Args:
        tenant_id: The tenant ID
        user_id: The user ID creating the item
        name: Item name
        description: Optional item description

    Returns:
        Dictionary with created item data
    """
    from app.features.items.repository import ItemRepository
    from app.features.tenants.model import Tenant
    from app.messaging import message_broker, Message
    from app.core.settings_factory import get_settings

    settings = get_settings()

    logger.info(f"Creating item '{name}' for tenant {tenant_id}")

    # Get tenant
    tenant = await Tenant.get_or_none(id=tenant_id)
    if not tenant:
        raise ValueError(f"Tenant {tenant_id} not found")

    # Create the item
    item = await ItemRepository.create_item(
        tenant=tenant,
        user_id=user_id,
        name=name,
        description=description,
    )

    item_data = {
        "id": item.id,
        "name": item.name,
        "description": item.description,
        "status": item.status,
        "tenant_id": tenant_id,
        "created_by_id": user_id,
        "created_at": item.created_at.isoformat(),
    }

    # Publish creation event to message brokers
    if settings.rabbitmq_enabled or settings.kafka_enabled:
        message = Message(
            topic="app.events.item.created",
            payload={
                "event_type": "item.created",
                **item_data,
            },
            tenant_id=tenant_id,
        )

        await message_broker.publish(message)
        logger.info(f"Published item.created event for item {item.id}")

    return item_data
