# app/observability/metrics.py
"""
Custom Prometheus metrics for business and application monitoring.

Provides metrics for:
- HTTP request latency and counts
- Database query performance
- Business events (signups, orders, etc.)
- Background task execution
- Cache hit/miss rates
"""

import logging
import time
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, Dict, List, Optional

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    Info,
    generate_latest,
    CONTENT_TYPE_LATEST,
)

logger = logging.getLogger(__name__)

# Create a custom registry (can also use default REGISTRY)
metrics_registry = CollectorRegistry()

# ============== HTTP Metrics ==============

http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code", "tenant_id"],
    registry=metrics_registry,
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=metrics_registry,
)

http_requests_in_progress = Gauge(
    "http_requests_in_progress",
    "Number of HTTP requests in progress",
    ["method", "endpoint"],
    registry=metrics_registry,
)

# ============== Database Metrics ==============

db_queries_total = Counter(
    "db_queries_total",
    "Total database queries",
    ["operation", "table", "tenant_id"],
    registry=metrics_registry,
)

db_query_duration_seconds = Histogram(
    "db_query_duration_seconds",
    "Database query duration in seconds",
    ["operation", "table"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5),
    registry=metrics_registry,
)

db_connections_active = Gauge(
    "db_connections_active",
    "Number of active database connections",
    registry=metrics_registry,
)

db_slow_queries_total = Counter(
    "db_slow_queries_total",
    "Total slow database queries (> threshold)",
    ["operation", "table"],
    registry=metrics_registry,
)

# ============== Cache Metrics ==============

cache_hits_total = Counter(
    "cache_hits_total",
    "Total cache hits",
    ["cache_name"],
    registry=metrics_registry,
)

cache_misses_total = Counter(
    "cache_misses_total",
    "Total cache misses",
    ["cache_name"],
    registry=metrics_registry,
)

cache_operations_duration_seconds = Histogram(
    "cache_operations_duration_seconds",
    "Cache operation duration in seconds",
    ["cache_name", "operation"],
    buckets=(0.0001, 0.0005, 0.001, 0.005, 0.01, 0.025, 0.05, 0.1),
    registry=metrics_registry,
)

# ============== Business Metrics ==============

user_signups_total = Counter(
    "user_signups_total",
    "Total user signups",
    ["tenant_id", "method"],  # method: email, oauth_google, etc.
    registry=metrics_registry,
)

user_logins_total = Counter(
    "user_logins_total",
    "Total user logins",
    ["tenant_id", "method", "success"],
    registry=metrics_registry,
)

active_users = Gauge(
    "active_users",
    "Number of active users (logged in within period)",
    ["tenant_id", "period"],  # period: 1h, 24h, 7d
    registry=metrics_registry,
)

api_keys_active = Gauge(
    "api_keys_active",
    "Number of active API keys",
    ["tenant_id"],
    registry=metrics_registry,
)

business_events_total = Counter(
    "business_events_total",
    "Total business events",
    ["event_type", "tenant_id"],
    registry=metrics_registry,
)

# ============== Background Task Metrics ==============

celery_tasks_total = Counter(
    "celery_tasks_total",
    "Total Celery tasks",
    ["task_name", "status"],  # status: started, success, failure, retry
    registry=metrics_registry,
)

celery_task_duration_seconds = Histogram(
    "celery_task_duration_seconds",
    "Celery task duration in seconds",
    ["task_name"],
    buckets=(0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0),
    registry=metrics_registry,
)

celery_tasks_in_progress = Gauge(
    "celery_tasks_in_progress",
    "Number of Celery tasks in progress",
    ["task_name"],
    registry=metrics_registry,
)

# ============== Error Metrics ==============

errors_total = Counter(
    "errors_total",
    "Total errors",
    ["error_type", "endpoint", "tenant_id"],
    registry=metrics_registry,
)

# ============== Application Info ==============

app_info = Info(
    "app",
    "Application information",
    registry=metrics_registry,
)


def set_app_info(
    version: str,
    environment: str,
    **extra: str,
) -> None:
    """Set application info metrics."""
    app_info.info({
        "version": version,
        "environment": environment,
        **extra,
    })


# ============== Tracking Functions ==============

def track_request(
    method: str,
    endpoint: str,
    status_code: int,
    duration: float,
    tenant_id: str = "unknown",
) -> None:
    """
    Track an HTTP request.

    Args:
        method: HTTP method (GET, POST, etc.)
        endpoint: Request endpoint/path
        status_code: HTTP status code
        duration: Request duration in seconds
        tenant_id: Tenant identifier
    """
    http_requests_total.labels(
        method=method,
        endpoint=endpoint,
        status_code=str(status_code),
        tenant_id=tenant_id,
    ).inc()

    http_request_duration_seconds.labels(
        method=method,
        endpoint=endpoint,
    ).observe(duration)

    # Track errors
    if status_code >= 400:
        error_type = "client_error" if status_code < 500 else "server_error"
        errors_total.labels(
            error_type=error_type,
            endpoint=endpoint,
            tenant_id=tenant_id,
        ).inc()


@contextmanager
def track_request_in_progress(method: str, endpoint: str):
    """Context manager to track requests in progress."""
    http_requests_in_progress.labels(method=method, endpoint=endpoint).inc()
    try:
        yield
    finally:
        http_requests_in_progress.labels(method=method, endpoint=endpoint).dec()


def track_db_query(
    operation: str,
    table: str,
    duration: float,
    tenant_id: str = "unknown",
    slow_threshold: float = 0.1,
) -> None:
    """
    Track a database query.

    Args:
        operation: Query operation (SELECT, INSERT, UPDATE, DELETE)
        table: Table name
        duration: Query duration in seconds
        tenant_id: Tenant identifier
        slow_threshold: Threshold for slow query detection (seconds)
    """
    db_queries_total.labels(
        operation=operation,
        table=table,
        tenant_id=tenant_id,
    ).inc()

    db_query_duration_seconds.labels(
        operation=operation,
        table=table,
    ).observe(duration)

    if duration > slow_threshold:
        db_slow_queries_total.labels(
            operation=operation,
            table=table,
        ).inc()


@contextmanager
def track_db_query_context(
    operation: str,
    table: str,
    tenant_id: str = "unknown",
    slow_threshold: float = 0.1,
):
    """Context manager for tracking database queries."""
    start = time.perf_counter()
    try:
        yield
    finally:
        duration = time.perf_counter() - start
        track_db_query(operation, table, duration, tenant_id, slow_threshold)


def track_cache_operation(
    cache_name: str,
    operation: str,
    hit: Optional[bool] = None,
    duration: float = 0,
) -> None:
    """
    Track a cache operation.

    Args:
        cache_name: Name of the cache
        operation: Operation type (get, set, delete)
        hit: Whether it was a cache hit (for get operations)
        duration: Operation duration in seconds
    """
    if hit is not None:
        if hit:
            cache_hits_total.labels(cache_name=cache_name).inc()
        else:
            cache_misses_total.labels(cache_name=cache_name).inc()

    if duration > 0:
        cache_operations_duration_seconds.labels(
            cache_name=cache_name,
            operation=operation,
        ).observe(duration)


def track_business_event(
    event_type: str,
    tenant_id: str = "unknown",
    **labels: str,
) -> None:
    """
    Track a business event.

    Args:
        event_type: Type of event (user_signup, order_created, etc.)
        tenant_id: Tenant identifier
        **labels: Additional labels (ignored, for future extensibility)
    """
    business_events_total.labels(
        event_type=event_type,
        tenant_id=tenant_id,
    ).inc()


def track_user_signup(
    tenant_id: str,
    method: str = "email",
) -> None:
    """Track a user signup."""
    user_signups_total.labels(
        tenant_id=tenant_id,
        method=method,
    ).inc()
    track_business_event("user_signup", tenant_id)


def track_user_login(
    tenant_id: str,
    method: str = "password",
    success: bool = True,
) -> None:
    """Track a user login attempt."""
    user_logins_total.labels(
        tenant_id=tenant_id,
        method=method,
        success=str(success).lower(),
    ).inc()


def track_celery_task(
    task_name: str,
    status: str,
    duration: Optional[float] = None,
) -> None:
    """
    Track a Celery task.

    Args:
        task_name: Name of the task
        status: Task status (started, success, failure, retry)
        duration: Task duration in seconds (for completed tasks)
    """
    celery_tasks_total.labels(
        task_name=task_name,
        status=status,
    ).inc()

    if duration is not None:
        celery_task_duration_seconds.labels(
            task_name=task_name,
        ).observe(duration)


@contextmanager
def track_celery_task_context(task_name: str):
    """Context manager for tracking Celery task execution."""
    celery_tasks_in_progress.labels(task_name=task_name).inc()
    celery_tasks_total.labels(task_name=task_name, status="started").inc()
    start = time.perf_counter()

    try:
        yield
        duration = time.perf_counter() - start
        celery_tasks_total.labels(task_name=task_name, status="success").inc()
        celery_task_duration_seconds.labels(task_name=task_name).observe(duration)
    except Exception:
        celery_tasks_total.labels(task_name=task_name, status="failure").inc()
        raise
    finally:
        celery_tasks_in_progress.labels(task_name=task_name).dec()


def track_error(
    error_type: str,
    endpoint: str = "unknown",
    tenant_id: str = "unknown",
) -> None:
    """Track an error occurrence."""
    errors_total.labels(
        error_type=error_type,
        endpoint=endpoint,
        tenant_id=tenant_id,
    ).inc()


# ============== Metrics Export ==============

def get_metrics() -> bytes:
    """Generate metrics output for Prometheus scraping."""
    return generate_latest(metrics_registry)


def get_metrics_content_type() -> str:
    """Get the content type for metrics response."""
    return CONTENT_TYPE_LATEST


# ============== Decorator ==============

def measure_time(
    metric_name: str = "function",
    labels: Optional[Dict[str, str]] = None,
):
    """
    Decorator to measure function execution time.

    Creates a histogram metric for the decorated function.
    """
    histogram = Histogram(
        f"{metric_name}_duration_seconds",
        f"Duration of {metric_name} in seconds",
        list((labels or {}).keys()) or ["function"],
        registry=metrics_registry,
    )

    def decorator(func: Callable):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            label_values = labels or {"function": func.__name__}
            start = time.perf_counter()
            try:
                return await func(*args, **kwargs)
            finally:
                duration = time.perf_counter() - start
                histogram.labels(**label_values).observe(duration)

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            label_values = labels or {"function": func.__name__}
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                duration = time.perf_counter() - start
                histogram.labels(**label_values).observe(duration)

        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator
