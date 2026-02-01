# app/core/task_broadcaster.py
"""
Task update broadcaster using Redis pub/sub.

This module enables Celery workers to broadcast task updates to the FastAPI
WebSocket server. Since Celery workers run in separate processes, we use
Redis pub/sub as the message bus.

Architecture:
    Celery Worker -> Redis Pub/Sub -> FastAPI -> WebSocket Clients
"""

import asyncio
import json
from typing import Any, Dict, Optional
from datetime import datetime

import redis.asyncio as aioredis

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings

logger = get_logger(__name__)
settings = get_settings()

# Redis channel for task updates
TASK_UPDATES_CHANNEL = "task:updates"


class TaskBroadcaster:
    """
    Handles broadcasting task updates via Redis pub/sub.

    Used by Celery workers to publish updates, and by the FastAPI
    WebSocket handler to subscribe to updates.
    """

    def __init__(self):
        self._redis: Optional[aioredis.Redis] = None
        self._pubsub: Optional[aioredis.client.PubSub] = None
        self._listener_task: Optional[asyncio.Task] = None
        self._running = False

    async def connect(self) -> None:
        """Connect to Redis for pub/sub operations."""
        if self._redis is None:
            redis_url = settings.celery_broker_url
            self._redis = aioredis.from_url(
                redis_url,
                encoding="utf-8",
                decode_responses=True,
            )
            logger.info("Task broadcaster connected to Redis")

    async def disconnect(self) -> None:
        """Disconnect from Redis and stop listener."""
        self._running = False

        if self._listener_task and not self._listener_task.done():
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass

        if self._pubsub:
            await self._pubsub.unsubscribe(TASK_UPDATES_CHANNEL)
            await self._pubsub.close()
            self._pubsub = None

        if self._redis:
            await self._redis.close()
            self._redis = None

        logger.info("Task broadcaster disconnected from Redis")

    async def publish_update(
        self,
        task_id: str,
        status: str,
        progress_current: int = 0,
        progress_total: int = 0,
        progress_message: Optional[str] = None,
        error_message: Optional[str] = None,
        result: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """
        Publish a task update to Redis.

        Called by Celery workers to broadcast updates.
        """
        if self._redis is None:
            await self.connect()

        progress_percent = None
        if progress_total > 0:
            progress_percent = round((progress_current / progress_total) * 100, 2)

        message = {
            "task_id": task_id,
            "status": status,
            "progress_current": progress_current,
            "progress_total": progress_total,
            "progress_percent": progress_percent,
            "progress_message": progress_message,
            "error_message": error_message,
            "result": result,
            "timestamp": datetime.utcnow().isoformat(),
        }

        try:
            await self._redis.publish(TASK_UPDATES_CHANNEL, json.dumps(message))
            logger.debug(f"Published task update for {task_id}: {status}")
            return True
        except Exception as e:
            logger.error(f"Failed to publish task update: {e}")
            return False

    async def start_listener(self, callback) -> None:
        """
        Start listening for task updates from Redis.

        The callback function will be called with each task update message.
        Used by the WebSocket handler to receive updates from Celery workers.
        """
        if self._redis is None:
            await self.connect()

        self._pubsub = self._redis.pubsub()
        await self._pubsub.subscribe(TASK_UPDATES_CHANNEL)

        self._running = True

        async def listener():
            try:
                while self._running:
                    message = await self._pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=1.0,
                    )
                    if message and message["type"] == "message":
                        try:
                            data = json.loads(message["data"])
                            await callback(data)
                        except json.JSONDecodeError as e:
                            logger.error(f"Failed to parse task update: {e}")
                        except Exception as e:
                            logger.error(f"Error in task update callback: {e}")
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.error(f"Task update listener error: {e}")

        self._listener_task = asyncio.create_task(listener())
        logger.info("Task update listener started")


# Global broadcaster instance
task_broadcaster = TaskBroadcaster()


# Synchronous helper for use in Celery tasks
def publish_task_update_sync(
    task_id: str,
    status: str,
    progress_current: int = 0,
    progress_total: int = 0,
    progress_message: Optional[str] = None,
    error_message: Optional[str] = None,
    result: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    Synchronous version of publish_update for use in Celery tasks.

    Uses a sync Redis client since Celery tasks may not be running
    in an async context.
    """
    import redis

    redis_url = settings.celery_broker_url
    redis_client = redis.from_url(redis_url, decode_responses=True)

    progress_percent = None
    if progress_total > 0:
        progress_percent = round((progress_current / progress_total) * 100, 2)

    message = {
        "task_id": task_id,
        "status": status,
        "progress_current": progress_current,
        "progress_total": progress_total,
        "progress_percent": progress_percent,
        "progress_message": progress_message,
        "error_message": error_message,
        "result": result,
        "timestamp": datetime.utcnow().isoformat(),
    }

    try:
        redis_client.publish(TASK_UPDATES_CHANNEL, json.dumps(message))
        logger.debug(f"Published task update (sync) for {task_id}: {status}")
        return True
    except Exception as e:
        logger.error(f"Failed to publish task update (sync): {e}")
        return False
    finally:
        redis_client.close()
