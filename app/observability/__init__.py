# app/observability/__init__.py
"""
Observability module for distributed tracing, metrics, and profiling.

Provides:
- OpenTelemetry distributed tracing with Jaeger export
- Prometheus custom metrics
- Performance profiling and slow query detection
- Deep health checks for all dependencies
"""

from app.observability.tracing import (
    init_tracing,
    get_tracer,
    trace_span,
    trace_function,
    add_span_attributes,
    get_current_trace_id,
)
from app.observability.metrics import (
    metrics_registry,
    track_request,
    track_db_query,
    track_business_event,
    track_user_signup,
    track_user_login,
    track_celery_task,
)
from app.observability.health import (
    health_checker,
    HealthStatus,
    HealthCheckResult,
)
from app.observability.profiling import (
    slow_query_detector,
    request_profiler,
    memory_profiler,
)
from app.observability.middleware import (
    ObservabilityMiddleware,
    setup_observability,
)

__all__ = [
    # Tracing
    "init_tracing",
    "get_tracer",
    "trace_span",
    "trace_function",
    "add_span_attributes",
    "get_current_trace_id",
    # Metrics
    "metrics_registry",
    "track_request",
    "track_db_query",
    "track_business_event",
    "track_user_signup",
    "track_user_login",
    "track_celery_task",
    # Health
    "health_checker",
    "HealthStatus",
    "HealthCheckResult",
    # Profiling
    "slow_query_detector",
    "request_profiler",
    "memory_profiler",
    # Middleware
    "ObservabilityMiddleware",
    "setup_observability",
]
