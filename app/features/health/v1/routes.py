# app/features/health/v1/routes.py

from typing import Dict, Any, Optional
from fastapi import APIRouter, Query, Response
from app.core.settings_factory import get_settings
from app.core.custom_logger import get_logger
from app.core.health import (
    get_health_checker,
    register_default_checks,
    HealthStatus,
)
from app.utils.response import create_success_response

router = APIRouter()

settings = get_settings()
logger = get_logger(__name__)

# Register default health checks on module load
register_default_checks()


async def check_database() -> Dict[str, Any]:
    """Check database connectivity."""
    try:
        from tortoise import Tortoise
        conn = Tortoise.get_connection("default")
        await conn.execute_query("SELECT 1")
        return {"status": "healthy", "latency_ms": None}
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


async def check_redis() -> Dict[str, Any]:
    """Check Redis connectivity (Celery broker)."""
    try:
        import redis.asyncio as redis
        from urllib.parse import urlparse

        parsed = urlparse(settings.celery_broker_url)
        host = parsed.hostname or "redis"
        port = parsed.port or 6379
        db = int(parsed.path.lstrip("/") or "0")

        client = redis.Redis(host=host, port=port, db=db)
        await client.ping()
        await client.close()
        return {"status": "healthy"}
    except Exception as e:
        logger.error(f"Redis health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}


async def check_rabbitmq() -> Optional[Dict[str, Any]]:
    """Check RabbitMQ connectivity (if enabled)."""
    if not settings.rabbitmq_enabled:
        return None

    try:
        import aio_pika
        connection = await aio_pika.connect_robust(
            settings.rabbitmq_url,
            timeout=5,
        )
        await connection.close()
        return {"status": "healthy", "enabled": True}
    except Exception as e:
        logger.error(f"RabbitMQ health check failed: {e}")
        return {"status": "unhealthy", "enabled": True, "error": str(e)}


async def check_kafka() -> Optional[Dict[str, Any]]:
    """Check Kafka connectivity (if enabled)."""
    if not settings.kafka_enabled:
        return None

    try:
        from aiokafka import AIOKafkaProducer
        producer = AIOKafkaProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
            request_timeout_ms=5000,
        )
        await producer.start()
        await producer.stop()
        return {"status": "healthy", "enabled": True}
    except Exception as e:
        logger.error(f"Kafka health check failed: {e}")
        return {"status": "unhealthy", "enabled": True, "error": str(e)}


async def check_celery_workers() -> Dict[str, Any]:
    """Check Celery worker status."""
    try:
        from app.core.celery_app import celery_app

        # Get active workers with timeout
        inspect = celery_app.control.inspect(timeout=2.0)
        active = inspect.active()

        if active is None:
            return {
                "status": "unhealthy",
                "workers": 0,
                "error": "No workers responding",
            }

        worker_count = len(active)
        active_tasks = sum(len(tasks) for tasks in active.values())

        return {
            "status": "healthy" if worker_count > 0 else "degraded",
            "workers": worker_count,
            "active_tasks": active_tasks,
            "worker_names": list(active.keys()),
        }
    except Exception as e:
        logger.error(f"Celery health check failed: {e}")
        return {"status": "unhealthy", "workers": 0, "error": str(e)}


@router.get("/", summary="Health check")
async def health_check():
    """Basic health check endpoint."""
    return create_success_response(
        {
            "status": "ok",
            "environment": settings.environment,
            "version": settings.app_version,
        }
    )


@router.get("/detailed", summary="Detailed health check")
async def detailed_health_check(
    include_workers: bool = Query(True, description="Include Celery worker status"),
):
    """
    Detailed health check including all services.

    Checks:
    - Database connectivity
    - Redis (Celery broker) connectivity
    - RabbitMQ connectivity (if enabled)
    - Kafka connectivity (if enabled)
    - Celery worker status (optional, can be slow)
    """
    # Run checks in parallel where possible
    db_status = await check_database()
    redis_status = await check_redis()
    rabbitmq_status = await check_rabbitmq()
    kafka_status = await check_kafka()

    # Celery check can be slow, make it optional
    celery_status = None
    if include_workers:
        celery_status = await check_celery_workers()

    # Determine overall status
    all_healthy = (
        db_status.get("status") == "healthy" and
        redis_status.get("status") == "healthy" and
        (rabbitmq_status is None or rabbitmq_status.get("status") == "healthy") and
        (kafka_status is None or kafka_status.get("status") == "healthy") and
        (celery_status is None or celery_status.get("status") in ("healthy", "degraded"))
    )

    overall_status = "healthy" if all_healthy else "unhealthy"

    response_data = {
        "status": overall_status,
        "environment": settings.environment,
        "version": settings.app_version,
        "services": {
            "database": db_status,
            "redis": redis_status,
        },
    }

    # Add optional services
    if rabbitmq_status:
        response_data["services"]["rabbitmq"] = rabbitmq_status
    if kafka_status:
        response_data["services"]["kafka"] = kafka_status
    if celery_status:
        response_data["services"]["celery"] = celery_status

    # Add broker configuration info
    response_data["config"] = {
        "rabbitmq_enabled": settings.rabbitmq_enabled,
        "kafka_enabled": settings.kafka_enabled,
    }

    return create_success_response(response_data)


@router.get("/ready", summary="Readiness check")
async def readiness_check():
    """
    Kubernetes-style readiness probe.

    Returns 200 if the service is ready to accept traffic.
    Checks only critical services (database).
    """
    db_status = await check_database()

    if db_status.get("status") != "healthy":
        from fastapi import HTTPException
        raise HTTPException(
            status_code=503,
            detail={"status": "not_ready", "database": db_status},
        )

    return create_success_response({"status": "ready"})


@router.get("/live", summary="Liveness check")
async def liveness_check():
    """
    Kubernetes-style liveness probe.

    Returns 200 if the service is alive.
    This is a simple check that doesn't verify external dependencies.
    """
    return create_success_response({"status": "alive"})


# ============================================================================
# Kubernetes-Compatible Endpoints (standard naming)
# ============================================================================

@router.get("/livez", summary="Kubernetes liveness probe")
async def livez(response: Response):
    """
    Kubernetes liveness probe endpoint.

    Returns 200 if the application is running.
    Failure triggers container restart.
    """
    checker = get_health_checker()
    is_live = await checker.is_live()

    if is_live:
        return {"status": "ok"}
    else:
        response.status_code = 503
        return {"status": "fail"}


@router.get("/readyz", summary="Kubernetes readiness probe")
async def readyz(response: Response):
    """
    Kubernetes readiness probe endpoint.

    Returns 200 if the application is ready to serve traffic.
    Failure removes pod from service load balancer.
    """
    checker = get_health_checker()
    is_ready = await checker.is_ready()

    if is_ready:
        return {"status": "ok"}
    else:
        response.status_code = 503
        return {"status": "fail", "message": "Service not ready"}


@router.get("/healthz", summary="Comprehensive health check")
async def healthz(
    response: Response,
    verbose: bool = Query(False, description="Include detailed check results"),
):
    """
    Comprehensive health check endpoint.

    Returns detailed status of all dependencies.
    Use verbose=true for full diagnostic information.
    """
    checker = get_health_checker()
    result = await checker.check_all(use_cache=not verbose)

    # Set response status based on health
    if result["status"] == HealthStatus.UNHEALTHY.value:
        response.status_code = 503
    elif result["status"] == HealthStatus.DEGRADED.value:
        response.status_code = 200  # Still serving but degraded

    if verbose:
        return result
    else:
        return {
            "status": result["status"],
            "uptime_seconds": result["uptime_seconds"],
        }


@router.get("/startup", summary="Startup probe")
async def startup_probe(response: Response):
    """
    Kubernetes startup probe endpoint.

    Returns 200 once the application has fully started.
    Use this for slow-starting containers.
    """
    checker = get_health_checker()

    # Check critical dependencies only
    result = await checker.check_all(use_cache=False)

    # Only check critical services for startup
    critical_healthy = True
    for name, check_result in result.get("checks", {}).items():
        check_config = checker._checks.get(name)
        if check_config and check_config.critical:
            if check_result.get("status") != HealthStatus.HEALTHY.value:
                critical_healthy = False
                break

    if critical_healthy:
        return {"status": "ok", "message": "Application started"}
    else:
        response.status_code = 503
        return {"status": "starting", "message": "Waiting for dependencies"}
