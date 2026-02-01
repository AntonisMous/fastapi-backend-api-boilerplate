# app/features/task_logs/v1/websocket.py
"""
WebSocket endpoint for real-time task updates.
"""

import json
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from app.core.custom_logger import get_logger
from app.core.websocket_manager import ws_manager
from app.features.task_logs.repository import TaskLogRepository

logger = get_logger(__name__)

router = APIRouter()


@router.websocket("/ws/tasks")
async def task_updates_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(None, description="JWT token for authentication"),
):
    """
    WebSocket endpoint for real-time task updates.

    Protocol:
    - Connect to /api/v1/tasks/ws/tasks
    - Send: {"action": "subscribe", "task_id": "task-uuid"}
    - Send: {"action": "unsubscribe", "task_id": "task-uuid"}
    - Receive: {"type": "task_update", "data": {...}}

    Optional authentication via query parameter:
    - /api/v1/tasks/ws/tasks?token=<jwt-token>

    Example client (JavaScript):
    ```javascript
    const ws = new WebSocket('ws://localhost:8000/api/v1/tasks/ws/tasks');

    ws.onopen = () => {
        ws.send(JSON.stringify({action: 'subscribe', task_id: 'abc-123'}));
    };

    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === 'task_update') {
            console.log('Task update:', data.data);
        }
    };
    ```
    """
    # Optional: Validate token here if authentication is required
    # For now, we allow unauthenticated connections for simplicity
    # In production, you may want to validate the JWT token

    await ws_manager.connect(websocket)

    try:
        # Send welcome message
        await websocket.send_json({
            "type": "connected",
            "message": "Connected to task updates WebSocket",
        })

        while True:
            try:
                # Receive message from client
                data = await websocket.receive_text()
                message = json.loads(data)

                action = message.get("action")
                task_id = message.get("task_id")

                if action == "subscribe" and task_id:
                    # Verify task exists (optional)
                    task_log = await TaskLogRepository.get_by_task_id(task_id)
                    if task_log:
                        await ws_manager.subscribe(websocket, task_id)

                        # Send current task state immediately
                        progress_percent = None
                        if task_log.progress_total > 0:
                            progress_percent = round(
                                (task_log.progress_current / task_log.progress_total) * 100, 2
                            )

                        await websocket.send_json({
                            "type": "task_update",
                            "data": {
                                "task_id": task_id,
                                "status": task_log.status.value,
                                "progress": {
                                    "current": task_log.progress_current,
                                    "total": task_log.progress_total,
                                    "percent": progress_percent,
                                    "message": task_log.progress_message,
                                },
                                "error_message": task_log.error_message,
                                "result": task_log.result,
                            }
                        })
                    else:
                        await websocket.send_json({
                            "type": "error",
                            "message": f"Task {task_id} not found",
                        })

                elif action == "unsubscribe" and task_id:
                    await ws_manager.unsubscribe(websocket, task_id)

                elif action == "ping":
                    await websocket.send_json({"type": "pong"})

                elif action == "stats":
                    await websocket.send_json({
                        "type": "stats",
                        "data": ws_manager.get_stats(),
                    })

                else:
                    await websocket.send_json({
                        "type": "error",
                        "message": f"Unknown action: {action}",
                    })

            except json.JSONDecodeError:
                await websocket.send_json({
                    "type": "error",
                    "message": "Invalid JSON message",
                })

    except WebSocketDisconnect:
        logger.debug("WebSocket client disconnected")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        await ws_manager.disconnect(websocket)


@router.get("/ws/stats", summary="Get WebSocket statistics")
async def get_websocket_stats():
    """Get statistics about active WebSocket connections."""
    return ws_manager.get_stats()
