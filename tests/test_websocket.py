# tests/test_websocket.py
"""
Tests for WebSocket task updates.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.websocket_manager import (
    WebSocketManager,
    TaskUpdate,
    notify_task_update,
    ws_manager,
)


class TestTaskUpdate:
    """Tests for TaskUpdate dataclass."""

    def test_task_update_creation(self):
        """Test creating a TaskUpdate."""
        update = TaskUpdate(
            task_id="test-123",
            status="started",
            progress_current=5,
            progress_total=10,
            progress_message="Processing...",
        )

        assert update.task_id == "test-123"
        assert update.status == "started"
        assert update.progress_current == 5
        assert update.progress_total == 10
        assert update.progress_message == "Processing..."

    def test_task_update_to_dict(self):
        """Test TaskUpdate.to_dict()."""
        update = TaskUpdate(
            task_id="test-123",
            status="success",
            progress_current=10,
            progress_total=10,
            progress_percent=100.0,
            result={"items": 10},
        )

        data = update.to_dict()

        assert data["type"] == "task_update"
        assert data["data"]["task_id"] == "test-123"
        assert data["data"]["status"] == "success"
        assert data["data"]["progress"]["current"] == 10
        assert data["data"]["progress"]["total"] == 10
        assert data["data"]["progress"]["percent"] == 100.0
        assert data["data"]["result"] == {"items": 10}


class TestWebSocketManager:
    """Tests for WebSocketManager."""

    @pytest.fixture
    def manager(self):
        """Create a fresh WebSocketManager for each test."""
        return WebSocketManager()

    @pytest.fixture
    def mock_websocket(self):
        """Create a mock WebSocket."""
        ws = AsyncMock()
        ws.client_state = MagicMock()
        from starlette.websockets import WebSocketState
        ws.client_state = WebSocketState.CONNECTED
        return ws

    @pytest.mark.asyncio
    async def test_connect(self, manager, mock_websocket):
        """Test WebSocket connection."""
        await manager.connect(mock_websocket)

        mock_websocket.accept.assert_called_once()
        assert mock_websocket in manager._connection_subscriptions
        assert manager.get_total_connections() == 1

    @pytest.mark.asyncio
    async def test_disconnect(self, manager, mock_websocket):
        """Test WebSocket disconnection."""
        await manager.connect(mock_websocket)
        await manager.subscribe(mock_websocket, "task-123")
        await manager.disconnect(mock_websocket)

        assert mock_websocket not in manager._connection_subscriptions
        assert "task-123" not in manager._task_subscribers
        assert manager.get_total_connections() == 0

    @pytest.mark.asyncio
    async def test_subscribe(self, manager, mock_websocket):
        """Test subscribing to a task."""
        await manager.connect(mock_websocket)
        await manager.subscribe(mock_websocket, "task-123")

        assert mock_websocket in manager._task_subscribers.get("task-123", set())
        assert "task-123" in manager._connection_subscriptions.get(mock_websocket, set())
        assert manager.get_subscriber_count("task-123") == 1

    @pytest.mark.asyncio
    async def test_unsubscribe(self, manager, mock_websocket):
        """Test unsubscribing from a task."""
        await manager.connect(mock_websocket)
        await manager.subscribe(mock_websocket, "task-123")
        await manager.unsubscribe(mock_websocket, "task-123")

        assert manager.get_subscriber_count("task-123") == 0
        assert "task-123" not in manager._connection_subscriptions.get(mock_websocket, set())

    @pytest.mark.asyncio
    async def test_broadcast_task_update(self, manager, mock_websocket):
        """Test broadcasting a task update."""
        await manager.connect(mock_websocket)
        await manager.subscribe(mock_websocket, "task-123")

        update = TaskUpdate(
            task_id="task-123",
            status="success",
            progress_current=10,
            progress_total=10,
        )

        notified = await manager.broadcast_task_update(update)

        assert notified == 1
        mock_websocket.send_json.assert_called()

    @pytest.mark.asyncio
    async def test_broadcast_no_subscribers(self, manager):
        """Test broadcasting with no subscribers."""
        update = TaskUpdate(
            task_id="task-456",
            status="success",
        )

        notified = await manager.broadcast_task_update(update)

        assert notified == 0

    def test_get_stats(self, manager):
        """Test getting WebSocket statistics."""
        stats = manager.get_stats()

        assert "total_connections" in stats
        assert "total_task_subscriptions" in stats
        assert "unique_tasks_subscribed" in stats


class TestNotifyTaskUpdate:
    """Tests for notify_task_update helper function."""

    @pytest.mark.asyncio
    async def test_notify_task_update(self):
        """Test the notify_task_update helper."""
        with patch.object(ws_manager, 'broadcast_task_update', new_callable=AsyncMock) as mock_broadcast:
            mock_broadcast.return_value = 1

            result = await notify_task_update(
                task_id="test-123",
                status="started",
                progress_current=5,
                progress_total=10,
                progress_message="Working...",
            )

            assert result == 1
            mock_broadcast.assert_called_once()
            call_args = mock_broadcast.call_args[0][0]
            assert call_args.task_id == "test-123"
            assert call_args.status == "started"
            assert call_args.progress_percent == 50.0

    @pytest.mark.asyncio
    async def test_notify_task_update_with_result(self):
        """Test notify_task_update with result data."""
        with patch.object(ws_manager, 'broadcast_task_update', new_callable=AsyncMock) as mock_broadcast:
            mock_broadcast.return_value = 2

            result = await notify_task_update(
                task_id="test-456",
                status="success",
                result={"processed": 100},
            )

            assert result == 2
            call_args = mock_broadcast.call_args[0][0]
            assert call_args.result == {"processed": 100}
