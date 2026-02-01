# tests/test_metrics.py
"""
Tests for Prometheus metrics.
"""

import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from app.core.metrics import (
    get_metrics,
    get_metrics_content_type,
    record_task_started,
    record_task_completed,
    record_task_retry,
    record_message_published,
    record_http_request,
    update_websocket_connections,
    record_websocket_message,
    TASK_EXECUTIONS_TOTAL,
    TASK_DURATION_SECONDS,
    TASK_RETRIES_TOTAL,
    TASKS_IN_PROGRESS,
    HTTP_REQUEST_TOTAL,
    MESSAGES_PUBLISHED_TOTAL,
    WEBSOCKET_CONNECTIONS_ACTIVE,
    WEBSOCKET_MESSAGES_SENT_TOTAL,
)


class TestMetricsOutput:
    """Tests for metrics output generation."""

    def test_get_metrics_returns_bytes(self):
        """Test that get_metrics returns bytes."""
        output = get_metrics()

        assert isinstance(output, bytes)

    def test_get_metrics_content_type(self):
        """Test metrics content type."""
        content_type = get_metrics_content_type()

        assert "text/plain" in content_type or "text/openmetrics" in content_type

    def test_metrics_contain_app_info(self):
        """Test that metrics contain app info."""
        output = get_metrics().decode('utf-8')

        assert "app_info" in output


class TestTaskMetrics:
    """Tests for task-related metrics."""

    def test_record_task_started(self):
        """Test recording task start."""
        # Get initial value
        initial = TASKS_IN_PROGRESS.labels(task_name="test_task")._value.get()

        record_task_started("test_task")

        # Verify increment
        new_value = TASKS_IN_PROGRESS.labels(task_name="test_task")._value.get()
        assert new_value == initial + 1

        # Cleanup
        TASKS_IN_PROGRESS.labels(task_name="test_task").dec()

    def test_record_task_completed_success(self):
        """Test recording task completion with success."""
        record_task_started("test_task_success")
        record_task_completed("test_task_success", "success", 1.5)

        # Check metrics were recorded
        output = get_metrics().decode('utf-8')
        assert "celery_task_executions_total" in output
        assert "celery_task_duration_seconds" in output

    def test_record_task_completed_failure(self):
        """Test recording task completion with failure."""
        record_task_started("test_task_failure")
        record_task_completed("test_task_failure", "failure", 0.5)

        output = get_metrics().decode('utf-8')
        assert "celery_task_executions_total" in output

    def test_record_task_retry(self):
        """Test recording task retry."""
        record_task_retry("test_task_retry")

        output = get_metrics().decode('utf-8')
        assert "celery_task_retries_total" in output


class TestHTTPMetrics:
    """Tests for HTTP-related metrics."""

    def test_record_http_request(self):
        """Test recording HTTP request metrics."""
        record_http_request("GET", "/api/v1/health", 200, 0.05)

        output = get_metrics().decode('utf-8')
        assert "http_requests_total" in output
        assert "http_request_duration_seconds" in output


class TestMessageBrokerMetrics:
    """Tests for message broker metrics."""

    def test_record_message_published(self):
        """Test recording message publication."""
        record_message_published("rabbitmq", "app.events.test", 0.01)

        output = get_metrics().decode('utf-8')
        assert "messages_published_total" in output
        assert "messages_publish_duration_seconds" in output


class TestWebSocketMetrics:
    """Tests for WebSocket metrics."""

    def test_update_websocket_connections(self):
        """Test updating WebSocket connection count."""
        update_websocket_connections(5)

        value = WEBSOCKET_CONNECTIONS_ACTIVE._value.get()
        assert value == 5

    def test_record_websocket_message(self):
        """Test recording WebSocket message."""
        record_websocket_message("task_update")

        output = get_metrics().decode('utf-8')
        assert "websocket_messages_sent_total" in output


class TestDynamicMetrics:
    """Tests for dynamic metric updates."""

    @pytest.mark.asyncio
    async def test_update_queue_metrics(self):
        """Test updating queue depth metrics."""
        from app.core.metrics import update_queue_metrics

        with patch('redis.from_url') as mock_redis:
            mock_client = MagicMock()
            mock_client.llen.return_value = 10
            mock_client.close = MagicMock()
            mock_redis.return_value = mock_client

            await update_queue_metrics()

            # Verify Redis was queried
            mock_client.llen.assert_called()

    @pytest.mark.asyncio
    async def test_update_worker_metrics(self):
        """Test updating worker count metrics."""
        from app.core.metrics import update_worker_metrics

        with patch('app.core.celery_app.celery_app') as mock_celery:
            mock_inspect = MagicMock()
            mock_inspect.active.return_value = {"worker1": [], "worker2": []}
            mock_celery.control.inspect.return_value = mock_inspect

            await update_worker_metrics()

            mock_celery.control.inspect.assert_called_once()

    @pytest.mark.asyncio
    async def test_update_dlq_metrics(self):
        """Test updating DLQ metrics."""
        from app.core.metrics import update_dlq_metrics

        with patch('app.features.task_logs.dlq_repository.DLQRepository.get_stats', new_callable=AsyncMock) as mock_stats:
            mock_stats.return_value = {
                "total": 100,
                "pending": 50,
                "retried": 30,
                "discarded": 20,
            }

            await update_dlq_metrics()

            mock_stats.assert_called_once()


class TestMetricsMiddleware:
    """Tests for Prometheus metrics middleware."""

    def test_get_route_path(self):
        """Test route path extraction."""
        from app.middleware.metrics import get_route_path

        # Create mock request
        mock_request = MagicMock()
        mock_request.url.path = "/api/v1/users/123"

        # Create mock route
        mock_route = MagicMock()
        mock_route.path = "/api/v1/users/{user_id}"

        from starlette.routing import Match
        mock_route.matches.return_value = (Match.FULL, {})
        mock_request.app.routes = [mock_route]
        mock_request.scope = {}

        path = get_route_path(mock_request)

        assert path == "/api/v1/users/{user_id}"
