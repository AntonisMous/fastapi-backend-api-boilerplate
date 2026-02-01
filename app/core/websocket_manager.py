# app/core/websocket_manager.py
"""
WebSocket connection manager for real-time task updates.
"""

import asyncio
import json
from typing import Dict, Set, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime

from fastapi import WebSocket
from starlette.websockets import WebSocketState

from app.core.custom_logger import get_logger

logger = get_logger(__name__)


@dataclass
class TaskUpdate:
    """Represents a task status update."""
    task_id: str
    status: str
    progress_current: int = 0
    progress_total: int = 0
    progress_percent: Optional[float] = None
    progress_message: Optional[str] = None
    error_message: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "type": "task_update",
            "data": {
                "task_id": self.task_id,
                "status": self.status,
                "progress": {
                    "current": self.progress_current,
                    "total": self.progress_total,
                    "percent": self.progress_percent,
                    "message": self.progress_message,
                },
                "error_message": self.error_message,
                "result": self.result,
                "timestamp": self.timestamp,
            }
        }


class WebSocketManager:
    """
    Manages WebSocket connections for real-time task updates.

    Supports:
    - Subscribing to specific task_id updates
    - Broadcasting updates to all subscribers of a task
    - Connection health monitoring with ping/pong
    """

    def __init__(self):
        # Map of task_id -> set of WebSocket connections
        self._task_subscribers: Dict[str, Set[WebSocket]] = {}
        # Map of WebSocket -> set of subscribed task_ids
        self._connection_subscriptions: Dict[WebSocket, Set[str]] = {}
        # Lock for thread-safe operations
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        """Accept a new WebSocket connection."""
        await websocket.accept()
        async with self._lock:
            self._connection_subscriptions[websocket] = set()
        logger.debug(f"WebSocket connected: {id(websocket)}")

    async def disconnect(self, websocket: WebSocket) -> None:
        """Handle WebSocket disconnection and cleanup subscriptions."""
        async with self._lock:
            # Get all task subscriptions for this connection
            subscriptions = self._connection_subscriptions.pop(websocket, set())

            # Remove from all task subscriber lists
            for task_id in subscriptions:
                if task_id in self._task_subscribers:
                    self._task_subscribers[task_id].discard(websocket)
                    # Clean up empty sets
                    if not self._task_subscribers[task_id]:
                        del self._task_subscribers[task_id]

        logger.debug(f"WebSocket disconnected: {id(websocket)}")

    async def subscribe(self, websocket: WebSocket, task_id: str) -> None:
        """Subscribe a connection to updates for a specific task."""
        async with self._lock:
            # Add to task subscribers
            if task_id not in self._task_subscribers:
                self._task_subscribers[task_id] = set()
            self._task_subscribers[task_id].add(websocket)

            # Track subscription on connection
            if websocket in self._connection_subscriptions:
                self._connection_subscriptions[websocket].add(task_id)

        logger.debug(f"WebSocket {id(websocket)} subscribed to task {task_id}")

        # Send confirmation
        await self._send_json(websocket, {
            "type": "subscribed",
            "task_id": task_id,
        })

    async def unsubscribe(self, websocket: WebSocket, task_id: str) -> None:
        """Unsubscribe a connection from a specific task."""
        async with self._lock:
            if task_id in self._task_subscribers:
                self._task_subscribers[task_id].discard(websocket)
                if not self._task_subscribers[task_id]:
                    del self._task_subscribers[task_id]

            if websocket in self._connection_subscriptions:
                self._connection_subscriptions[websocket].discard(task_id)

        logger.debug(f"WebSocket {id(websocket)} unsubscribed from task {task_id}")

        # Send confirmation
        await self._send_json(websocket, {
            "type": "unsubscribed",
            "task_id": task_id,
        })

    async def broadcast_task_update(self, update: TaskUpdate) -> int:
        """
        Broadcast a task update to all subscribers.

        Returns the number of connections notified.
        """
        async with self._lock:
            subscribers = self._task_subscribers.get(update.task_id, set()).copy()

        if not subscribers:
            return 0

        message = update.to_dict()
        notified = 0
        failed_connections = []

        for websocket in subscribers:
            try:
                if await self._send_json(websocket, message):
                    notified += 1
                else:
                    failed_connections.append(websocket)
            except Exception as e:
                logger.warning(f"Failed to send update to WebSocket: {e}")
                failed_connections.append(websocket)

        # Clean up failed connections
        for websocket in failed_connections:
            await self.disconnect(websocket)

        return notified

    async def _send_json(self, websocket: WebSocket, data: Dict[str, Any]) -> bool:
        """Send JSON data to a WebSocket, returning True on success."""
        try:
            if websocket.client_state == WebSocketState.CONNECTED:
                await websocket.send_json(data)
                return True
            return False
        except Exception as e:
            logger.warning(f"Failed to send WebSocket message: {e}")
            return False

    def get_subscriber_count(self, task_id: str) -> int:
        """Get the number of subscribers for a task."""
        return len(self._task_subscribers.get(task_id, set()))

    def get_total_connections(self) -> int:
        """Get total number of active WebSocket connections."""
        return len(self._connection_subscriptions)

    def get_stats(self) -> Dict[str, Any]:
        """Get WebSocket manager statistics."""
        return {
            "total_connections": self.get_total_connections(),
            "total_task_subscriptions": sum(
                len(subs) for subs in self._task_subscribers.values()
            ),
            "unique_tasks_subscribed": len(self._task_subscribers),
        }


# Global WebSocket manager instance
ws_manager = WebSocketManager()


async def notify_task_update(
    task_id: str,
    status: str,
    progress_current: int = 0,
    progress_total: int = 0,
    progress_message: Optional[str] = None,
    error_message: Optional[str] = None,
    result: Optional[Dict[str, Any]] = None,
) -> int:
    """
    Helper function to notify subscribers of a task update.

    Can be called from anywhere in the application (e.g., Celery tasks).
    Returns the number of connections notified.
    """
    progress_percent = None
    if progress_total > 0:
        progress_percent = round((progress_current / progress_total) * 100, 2)

    update = TaskUpdate(
        task_id=task_id,
        status=status,
        progress_current=progress_current,
        progress_total=progress_total,
        progress_percent=progress_percent,
        progress_message=progress_message,
        error_message=error_message,
        result=result,
    )

    return await ws_manager.broadcast_task_update(update)
