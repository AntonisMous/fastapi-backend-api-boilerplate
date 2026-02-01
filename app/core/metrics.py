# app/core/metrics.py
"""
Prometheus metrics for application monitoring.

Provides metrics for:
- HTTP request latency and counts
- Task execution (counts, duration, status)
- Queue depth and worker status
- Database and message broker health
"""

from typing import Callable, Optional
from functools import wraps
import time

from prometheus_client import (
    Counter,
    Histogram,
    Gauge,
    Info,
    CollectorRegistry,
    generate_latest,
    CONTENT_TYPE_LATEST,
    multiprocess,
    REGISTRY,
)

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings

logger = get_logger(__name__)
settings = get_settings()


# Application info
APP_INFO = Info(
    "app",
    "Application information",
)
APP_INFO.info({
    "name": settings.app_name,
    "version": settings.app_version,
    "environment": settings.environment,
})

# HTTP Request Metrics
HTTP_REQUEST_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "http_requests_in_progress",
    "Number of HTTP requests in progress",
    ["method", "endpoint"],
)

# Task Metrics
TASK_EXECUTIONS_TOTAL = Counter(
    "celery_task_executions_total",
    "Total Celery task executions",
    ["task_name", "status"],
)

TASK_DURATION_SECONDS = Histogram(
    "celery_task_duration_seconds",
    "Celery task duration in seconds",
    ["task_name"],
    buckets=(0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0),
)

TASK_RETRIES_TOTAL = Counter(
    "celery_task_retries_total",
    "Total Celery task retries",
    ["task_name"],
)

TASKS_IN_PROGRESS = Gauge(
    "celery_tasks_in_progress",
    "Number of tasks currently being processed",
    ["task_name"],
)

# Queue Metrics
QUEUE_DEPTH = Gauge(
    "celery_queue_depth",
    "Number of tasks in each queue",
    ["queue_name"],
)

ACTIVE_WORKERS = Gauge(
    "celery_active_workers",
    "Number of active Celery workers",
)

# Dead Letter Queue Metrics
DLQ_ENTRIES_TOTAL = Gauge(
    "dlq_entries_total",
    "Total entries in the Dead Letter Queue",
    ["status"],
)

# Database Metrics
DB_CONNECTIONS_ACTIVE = Gauge(
    "db_connections_active",
    "Number of active database connections",
)

DB_QUERY_DURATION_SECONDS = Histogram(
    "db_query_duration_seconds",
    "Database query duration in seconds",
    ["operation"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0),
)

# Message Broker Metrics
MESSAGES_PUBLISHED_TOTAL = Counter(
    "messages_published_total",
    "Total messages published to message brokers",
    ["broker", "topic"],
)

MESSAGES_PUBLISH_DURATION_SECONDS = Histogram(
    "messages_publish_duration_seconds",
    "Message publish duration in seconds",
    ["broker"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5),
)

# WebSocket Metrics
WEBSOCKET_CONNECTIONS_ACTIVE = Gauge(
    "websocket_connections_active",
    "Number of active WebSocket connections",
)

WEBSOCKET_MESSAGES_SENT_TOTAL = Counter(
    "websocket_messages_sent_total",
    "Total WebSocket messages sent",
    ["message_type"],
)


def get_metrics() -> bytes:
    """Generate Prometheus metrics output."""
    return generate_latest(REGISTRY)


def get_metrics_content_type() -> str:
    """Get the content type for Prometheus metrics."""
    return CONTENT_TYPE_LATEST


# Helper functions for recording metrics
def record_task_started(task_name: str) -> None:
    """Record that a task has started."""
    TASKS_IN_PROGRESS.labels(task_name=task_name).inc()


def record_task_completed(
    task_name: str,
    status: str,
    duration_seconds: float,
) -> None:
    """Record that a task has completed."""
    TASK_EXECUTIONS_TOTAL.labels(task_name=task_name, status=status).inc()
    TASK_DURATION_SECONDS.labels(task_name=task_name).observe(duration_seconds)
    TASKS_IN_PROGRESS.labels(task_name=task_name).dec()


def record_task_retry(task_name: str) -> None:
    """Record that a task is being retried."""
    TASK_RETRIES_TOTAL.labels(task_name=task_name).inc()


def record_message_published(
    broker: str,
    topic: str,
    duration_seconds: float,
) -> None:
    """Record that a message was published."""
    MESSAGES_PUBLISHED_TOTAL.labels(broker=broker, topic=topic).inc()
    MESSAGES_PUBLISH_DURATION_SECONDS.labels(broker=broker).observe(duration_seconds)


def record_http_request(
    method: str,
    endpoint: str,
    status_code: int,
    duration_seconds: float,
) -> None:
    """Record an HTTP request."""
    HTTP_REQUEST_TOTAL.labels(
        method=method,
        endpoint=endpoint,
        status_code=status_code,
    ).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(
        method=method,
        endpoint=endpoint,
    ).observe(duration_seconds)


async def update_queue_metrics() -> None:
    """Update queue depth metrics from Redis."""
    try:
        import redis
        redis_client = redis.from_url(
            settings.celery_broker_url,
            decode_responses=True,
        )

        queues = ["celery", "high_priority", "bulk", "periodic", "dlq"]
        for queue in queues:
            try:
                depth = redis_client.llen(queue)
                QUEUE_DEPTH.labels(queue_name=queue).set(depth)
            except Exception:
                pass

        redis_client.close()
    except Exception as e:
        logger.warning(f"Failed to update queue metrics: {e}")


async def update_worker_metrics() -> None:
    """Update active worker count from Celery."""
    try:
        from app.core.celery_app import celery_app

        inspect = celery_app.control.inspect()
        active = inspect.active()

        if active:
            ACTIVE_WORKERS.set(len(active))
        else:
            ACTIVE_WORKERS.set(0)
    except Exception as e:
        logger.warning(f"Failed to update worker metrics: {e}")


async def update_dlq_metrics() -> None:
    """Update DLQ metrics from database."""
    try:
        from app.features.task_logs.dlq_repository import DLQRepository
        from app.features.task_logs.dlq_model import DLQStatus

        stats = await DLQRepository.get_stats()

        DLQ_ENTRIES_TOTAL.labels(status="pending").set(stats.get("pending", 0))
        DLQ_ENTRIES_TOTAL.labels(status="retried").set(stats.get("retried", 0))
        DLQ_ENTRIES_TOTAL.labels(status="discarded").set(stats.get("discarded", 0))
    except Exception as e:
        logger.warning(f"Failed to update DLQ metrics: {e}")


def update_websocket_connections(count: int) -> None:
    """Update active WebSocket connection count."""
    WEBSOCKET_CONNECTIONS_ACTIVE.set(count)


def record_websocket_message(message_type: str) -> None:
    """Record a WebSocket message sent."""
    WEBSOCKET_MESSAGES_SENT_TOTAL.labels(message_type=message_type).inc()
