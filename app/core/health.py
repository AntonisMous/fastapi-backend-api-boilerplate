# app/core/health.py
"""
Health check system for monitoring application and dependency health.

Provides Kubernetes-compatible health endpoints:
- /livez - Liveness probe (is the app running?)
- /readyz - Readiness probe (is the app ready to serve traffic?)
- /healthz - Combined health check with detailed status

Each dependency check can be configured with timeouts and criticality.
"""

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Awaitable

from app.core.custom_logger import get_logger

logger = get_logger(__name__)


class HealthStatus(str, Enum):
    """Health check status values."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"  # Some non-critical checks failed
    UNHEALTHY = "unhealthy"


@dataclass
class CheckResult:
    """Result of a single health check."""
    name: str
    status: HealthStatus
    latency_ms: float
    message: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status.value,
            "latency_ms": round(self.latency_ms, 2),
            "message": self.message,
            "details": self.details,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class HealthCheck:
    """Configuration for a health check."""
    name: str
    check_fn: Callable[[], Awaitable[bool]]
    timeout_seconds: float = 5.0
    critical: bool = True  # If True, failure makes app unhealthy
    description: str = ""


class HealthChecker:
    """
    Manages health checks for the application.

    Supports:
    - Multiple dependency checks (DB, Redis, etc.)
    - Configurable timeouts per check
    - Critical vs non-critical checks
    - Caching of results
    """

    def __init__(self, cache_ttl_seconds: float = 5.0):
        self._checks: Dict[str, HealthCheck] = {}
        self._cache_ttl = cache_ttl_seconds
        self._last_check: Optional[datetime] = None
        self._cached_results: Dict[str, CheckResult] = {}
        self._app_start_time = datetime.utcnow()

    def register(
        self,
        name: str,
        check_fn: Callable[[], Awaitable[bool]],
        timeout_seconds: float = 5.0,
        critical: bool = True,
        description: str = "",
    ) -> None:
        """
        Register a health check.

        Args:
            name: Unique name for the check
            check_fn: Async function that returns True if healthy
            timeout_seconds: Timeout for the check
            critical: Whether failure makes app unhealthy
            description: Human-readable description
        """
        self._checks[name] = HealthCheck(
            name=name,
            check_fn=check_fn,
            timeout_seconds=timeout_seconds,
            critical=critical,
            description=description,
        )
        logger.info(f"Registered health check: {name}")

    def unregister(self, name: str) -> None:
        """Remove a health check."""
        if name in self._checks:
            del self._checks[name]

    async def _run_check(self, check: HealthCheck) -> CheckResult:
        """Run a single health check with timeout."""
        start_time = time.time()

        try:
            result = await asyncio.wait_for(
                check.check_fn(),
                timeout=check.timeout_seconds,
            )

            latency_ms = (time.time() - start_time) * 1000

            if result:
                return CheckResult(
                    name=check.name,
                    status=HealthStatus.HEALTHY,
                    latency_ms=latency_ms,
                )
            else:
                return CheckResult(
                    name=check.name,
                    status=HealthStatus.UNHEALTHY,
                    latency_ms=latency_ms,
                    message="Check returned False",
                )

        except asyncio.TimeoutError:
            latency_ms = (time.time() - start_time) * 1000
            return CheckResult(
                name=check.name,
                status=HealthStatus.UNHEALTHY,
                latency_ms=latency_ms,
                message=f"Timeout after {check.timeout_seconds}s",
            )

        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            return CheckResult(
                name=check.name,
                status=HealthStatus.UNHEALTHY,
                latency_ms=latency_ms,
                message=str(e),
            )

    async def check_all(self, use_cache: bool = True) -> Dict[str, Any]:
        """
        Run all health checks.

        Args:
            use_cache: Whether to use cached results if available

        Returns:
            Dictionary with overall status and individual check results
        """
        # Check cache
        if use_cache and self._last_check:
            cache_age = (datetime.utcnow() - self._last_check).total_seconds()
            if cache_age < self._cache_ttl and self._cached_results:
                return self._build_response(self._cached_results)

        # Run all checks in parallel
        start_time = time.time()
        tasks = [self._run_check(check) for check in self._checks.values()]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Process results
        check_results: Dict[str, CheckResult] = {}
        for i, result in enumerate(results):
            check_name = list(self._checks.keys())[i]
            if isinstance(result, Exception):
                check_results[check_name] = CheckResult(
                    name=check_name,
                    status=HealthStatus.UNHEALTHY,
                    latency_ms=0,
                    message=f"Check error: {result}",
                )
            else:
                check_results[check_name] = result

        # Update cache
        self._cached_results = check_results
        self._last_check = datetime.utcnow()

        total_latency = (time.time() - start_time) * 1000
        return self._build_response(check_results, total_latency)

    def _build_response(
        self,
        results: Dict[str, CheckResult],
        total_latency_ms: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Build the health check response."""
        # Determine overall status
        critical_failed = False
        non_critical_failed = False

        for name, result in results.items():
            if result.status != HealthStatus.HEALTHY:
                check = self._checks.get(name)
                if check and check.critical:
                    critical_failed = True
                else:
                    non_critical_failed = True

        if critical_failed:
            overall_status = HealthStatus.UNHEALTHY
        elif non_critical_failed:
            overall_status = HealthStatus.DEGRADED
        else:
            overall_status = HealthStatus.HEALTHY

        # Calculate uptime
        uptime_seconds = (datetime.utcnow() - self._app_start_time).total_seconds()

        return {
            "status": overall_status.value,
            "timestamp": datetime.utcnow().isoformat(),
            "uptime_seconds": round(uptime_seconds, 2),
            "total_latency_ms": round(total_latency_ms, 2) if total_latency_ms else None,
            "checks": {
                name: result.to_dict()
                for name, result in results.items()
            },
        }

    async def is_live(self) -> bool:
        """
        Liveness check - is the application running?

        This should be a quick check that doesn't depend on external services.
        """
        return True

    async def is_ready(self) -> bool:
        """
        Readiness check - is the application ready to serve traffic?

        Checks all critical dependencies.
        """
        results = await self.check_all(use_cache=True)
        return results["status"] != HealthStatus.UNHEALTHY.value


# Global health checker instance
_health_checker: Optional[HealthChecker] = None


def get_health_checker() -> HealthChecker:
    """Get or create the health checker singleton."""
    global _health_checker
    if _health_checker is None:
        _health_checker = HealthChecker()
    return _health_checker


# ============================================================================
# Built-in Health Checks
# ============================================================================

async def check_database() -> bool:
    """Check database connectivity."""
    try:
        from tortoise import Tortoise
        conn = Tortoise.get_connection("default")
        await conn.execute_query("SELECT 1")
        return True
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return False


async def check_redis() -> bool:
    """Check Redis connectivity."""
    try:
        import redis.asyncio as aioredis
        from app.core.settings_factory import get_settings

        settings = get_settings()
        client = aioredis.from_url(settings.celery_broker_url)
        await client.ping()
        await client.close()
        return True
    except Exception as e:
        logger.error(f"Redis health check failed: {e}")
        return False


async def check_rabbitmq() -> bool:
    """Check RabbitMQ connectivity."""
    try:
        from app.core.settings_factory import get_settings
        import aio_pika

        settings = get_settings()
        if not settings.rabbitmq_enabled:
            return True  # Skip if not enabled

        connection = await aio_pika.connect_robust(
            settings.rabbitmq_url,
            timeout=5.0,
        )
        await connection.close()
        return True
    except Exception as e:
        logger.error(f"RabbitMQ health check failed: {e}")
        return False


async def check_kafka() -> bool:
    """Check Kafka connectivity."""
    try:
        from app.core.settings_factory import get_settings
        from aiokafka import AIOKafkaProducer

        settings = get_settings()
        if not settings.kafka_enabled:
            return True  # Skip if not enabled

        producer = AIOKafkaProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
        )
        await producer.start()
        await producer.stop()
        return True
    except Exception as e:
        logger.error(f"Kafka health check failed: {e}")
        return False


async def check_celery() -> bool:
    """Check Celery worker connectivity."""
    try:
        from app.core.celery_app import celery_app

        # Ping celery workers
        inspect = celery_app.control.inspect()
        stats = inspect.stats()

        # If stats is None or empty, no workers are running
        if not stats:
            logger.warning("No Celery workers responding")
            return False

        return True
    except Exception as e:
        logger.error(f"Celery health check failed: {e}")
        return False


def register_default_checks(checker: Optional[HealthChecker] = None) -> None:
    """Register all default health checks."""
    checker = checker or get_health_checker()

    checker.register(
        name="database",
        check_fn=check_database,
        timeout_seconds=5.0,
        critical=True,
        description="PostgreSQL database connectivity",
    )

    checker.register(
        name="redis",
        check_fn=check_redis,
        timeout_seconds=3.0,
        critical=True,
        description="Redis cache/broker connectivity",
    )

    checker.register(
        name="rabbitmq",
        check_fn=check_rabbitmq,
        timeout_seconds=5.0,
        critical=False,  # Non-critical if not using message brokers
        description="RabbitMQ message broker connectivity",
    )

    checker.register(
        name="kafka",
        check_fn=check_kafka,
        timeout_seconds=5.0,
        critical=False,
        description="Kafka message broker connectivity",
    )

    checker.register(
        name="celery",
        check_fn=check_celery,
        timeout_seconds=10.0,
        critical=False,  # App can work without workers
        description="Celery worker availability",
    )

    logger.info("Default health checks registered")
