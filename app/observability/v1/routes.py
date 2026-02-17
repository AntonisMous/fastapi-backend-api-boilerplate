# app/observability/v1/routes.py
"""
Observability API endpoints.

Provides endpoints for:
- Deep health checks
- Prometheus metrics
- Profiling data
- Slow query analysis
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user
from app.features.users.model import User
from app.observability.health import (
    health_checker,
    liveness_check,
    readiness_check,
    startup_check,
    HealthStatus,
)
from app.observability.metrics import (
    get_metrics,
    get_metrics_content_type,
)
from app.observability.profiling import (
    slow_query_detector,
    request_profiler,
    memory_profiler,
    CPUProfiler,
)
from app.utils.response import create_success_response

router = APIRouter()


# ============== Health Checks ==============

@router.get("/health", summary="Deep health check")
async def deep_health_check():
    """
    Comprehensive health check of all dependencies.

    Checks database, Redis, message brokers, disk, memory, and CPU.
    Returns overall status and individual check results.
    """
    report = await health_checker.run_all()

    # Return appropriate status code based on health
    status_code = 200
    if report.status == HealthStatus.UNHEALTHY:
        status_code = 503
    elif report.status == HealthStatus.DEGRADED:
        status_code = 200  # Still operational

    return Response(
        content=str(report.to_dict()),
        media_type="application/json",
        status_code=status_code,
    )


@router.get("/health/live", summary="Liveness probe")
async def liveness_probe():
    """
    Kubernetes liveness probe.

    Returns 200 if the application is running.
    Used to determine if the container should be restarted.
    """
    result = await liveness_check()

    return {
        "status": result.status.value,
        "message": result.message,
    }


@router.get("/health/ready", summary="Readiness probe")
async def readiness_probe():
    """
    Kubernetes readiness probe.

    Returns 200 if the application can serve traffic.
    Checks critical dependencies (database, Redis).
    """
    result = await readiness_check()

    status_code = 200 if result.status == HealthStatus.HEALTHY else 503

    return Response(
        content=str({
            "status": result.status.value,
            "message": result.message,
        }),
        media_type="application/json",
        status_code=status_code,
    )


@router.get("/health/startup", summary="Startup probe")
async def startup_probe():
    """
    Kubernetes startup probe.

    Returns 200 once the application has fully started.
    """
    result = await startup_check()

    return {
        "status": result.status.value,
        "message": result.message,
    }


# ============== Prometheus Metrics ==============

@router.get("/prometheus", summary="Prometheus metrics")
async def prometheus_metrics():
    """
    Expose Prometheus metrics for scraping.

    Returns metrics in Prometheus text format.
    """
    return Response(
        content=get_metrics(),
        media_type=get_metrics_content_type(),
    )


# ============== Profiling Endpoints (Admin Only) ==============

@router.get("/profiling/slow-queries", summary="Get slow queries (Admin)")
async def get_slow_queries(
    limit: int = Query(50, ge=1, le=500),
    hours: int = Query(24, ge=1, le=168),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get recent slow database queries.

    Shows queries that exceeded the slow query threshold.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    queries = slow_query_detector.get_slow_queries(limit=limit, since=since)

    return create_success_response(
        {
            "queries": [
                {
                    "query": q.query[:500],
                    "duration_ms": round(q.duration_ms, 2),
                    "table": q.table,
                    "operation": q.operation,
                    "timestamp": q.timestamp.isoformat(),
                }
                for q in queries
            ],
            "summary": slow_query_detector.get_summary(),
            "threshold_ms": slow_query_detector.threshold_ms,
        },
        request_id=get_correlation_id(),
    )


@router.get("/profiling/slow-queries/stats", summary="Get query statistics (Admin)")
async def get_query_stats(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get aggregated query statistics.

    Shows query counts and timing by operation and table.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    return create_success_response(
        {
            "stats": slow_query_detector.get_query_stats(),
            "summary": slow_query_detector.get_summary(),
        },
        request_id=get_correlation_id(),
    )


@router.delete("/profiling/slow-queries", summary="Clear slow queries (Admin)")
async def clear_slow_queries(
    current_user: User = Depends(get_current_active_user),
):
    """
    Clear stored slow queries.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    slow_query_detector.clear()

    return create_success_response(
        {"message": "Slow queries cleared"},
        request_id=get_correlation_id(),
    )


@router.get("/profiling/requests", summary="Get slow request profiles (Admin)")
async def get_request_profiles(
    limit: int = Query(50, ge=1, le=200),
    path: Optional[str] = Query(None),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get slow request profiles.

    Shows requests that exceeded the slow request threshold
    with detailed timing breakdown.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    profiles = request_profiler.get_profiles(limit=limit, path_filter=path)

    return create_success_response(
        {
            "profiles": [
                {
                    "request_id": p.request_id,
                    "method": p.method,
                    "path": p.path,
                    "total_duration_ms": round(p.total_duration_ms, 2),
                    "db_time_ms": round(p.db_time_ms, 2),
                    "db_queries": p.db_queries,
                    "slow_queries_count": len(p.slow_queries),
                    "user_id": p.user_id,
                    "tenant_id": p.tenant_id,
                    "timestamp": p.timestamp.isoformat(),
                }
                for p in profiles
            ],
            "summary": request_profiler.get_summary(),
        },
        request_id=get_correlation_id(),
    )


@router.get("/profiling/memory", summary="Get memory snapshots (Admin)")
async def get_memory_snapshots(
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get memory usage snapshots.

    Shows memory usage over time for leak detection.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    return create_success_response(
        {
            "snapshots": memory_profiler.get_snapshots(limit=limit),
            "growth": memory_profiler.get_growth(),
        },
        request_id=get_correlation_id(),
    )


@router.post("/profiling/memory/snapshot", summary="Take memory snapshot (Admin)")
async def take_memory_snapshot(
    label: str = Query("manual"),
    current_user: User = Depends(get_current_active_user),
):
    """
    Take a memory usage snapshot.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    snapshot = memory_profiler.take_snapshot(label=label)

    return create_success_response(
        {"snapshot": snapshot},
        request_id=get_correlation_id(),
    )


@router.post("/profiling/memory/gc", summary="Force garbage collection (Admin)")
async def force_garbage_collection(
    current_user: User = Depends(get_current_active_user),
):
    """
    Force garbage collection and return stats.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    result = memory_profiler.force_gc()

    return create_success_response(
        {"gc_result": result},
        request_id=get_correlation_id(),
    )


# ============== Tracing Info ==============

@router.get("/tracing/info", summary="Get tracing configuration")
async def get_tracing_info():
    """
    Get current tracing configuration.

    Shows whether tracing is enabled and the configured endpoint.
    """
    from app.observability.tracing import get_tracer, get_current_trace_id

    tracer = get_tracer()

    return create_success_response(
        {
            "enabled": tracer is not None,
            "current_trace_id": get_current_trace_id(),
        },
        request_id=get_correlation_id(),
    )


# ============== Debug Endpoints (Development Only) ==============

@router.get("/debug/config", summary="Get app configuration (Admin)")
async def get_app_config(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get application configuration (non-sensitive).

    **Admin access required. Development only.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    from app.core.settings_factory import get_settings

    settings = get_settings()

    # Only expose non-sensitive settings
    safe_settings = {
        "environment": getattr(settings, "environment", "unknown"),
        "debug": getattr(settings, "debug", False),
        "service_name": getattr(settings, "service_name", "unknown"),
        "tracing_enabled": getattr(settings, "tracing_enabled", False),
        "rabbitmq_enabled": getattr(settings, "rabbitmq_enabled", False),
        "kafka_enabled": getattr(settings, "kafka_enabled", False),
    }

    return create_success_response(
        {"config": safe_settings},
        request_id=get_correlation_id(),
    )
