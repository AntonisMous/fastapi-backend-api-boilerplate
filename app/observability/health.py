# app/observability/health.py
"""
Deep health checks for all application dependencies.

Provides comprehensive health checking for:
- Database connectivity and performance
- Redis connectivity
- Message brokers (RabbitMQ, Kafka)
- External APIs
- Disk space
- Memory usage
"""

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

import psutil

logger = logging.getLogger(__name__)


class HealthStatus(str, Enum):
    """Health check status."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class HealthCheckResult:
    """Result of a single health check."""
    name: str
    status: HealthStatus
    latency_ms: float = 0
    message: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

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
class HealthReport:
    """Aggregated health report."""
    status: HealthStatus
    checks: List[HealthCheckResult]
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    version: str = "1.0.0"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status.value,
            "timestamp": self.timestamp.isoformat(),
            "version": self.version,
            "checks": {check.name: check.to_dict() for check in self.checks},
        }


class HealthChecker:
    """
    Comprehensive health checker for all dependencies.

    Usage:
        checker = HealthChecker()
        checker.register("database", check_database)
        checker.register("redis", check_redis)

        report = await checker.run_all()
    """

    def __init__(self):
        self._checks: Dict[str, Callable] = {}
        self._thresholds = {
            "latency_warning_ms": 500,
            "latency_critical_ms": 2000,
            "disk_warning_percent": 80,
            "disk_critical_percent": 95,
            "memory_warning_percent": 80,
            "memory_critical_percent": 95,
        }

    def register(
        self,
        name: str,
        check_fn: Callable,
        critical: bool = True,
    ) -> None:
        """
        Register a health check.

        Args:
            name: Check name
            check_fn: Async function that returns HealthCheckResult
            critical: If True, failure makes overall status unhealthy
        """
        self._checks[name] = {"fn": check_fn, "critical": critical}

    async def run_check(self, name: str) -> HealthCheckResult:
        """Run a single health check."""
        if name not in self._checks:
            return HealthCheckResult(
                name=name,
                status=HealthStatus.UNKNOWN,
                message=f"Check '{name}' not registered",
            )

        check = self._checks[name]
        start = time.perf_counter()

        try:
            result = await check["fn"]()
            result.latency_ms = (time.perf_counter() - start) * 1000
            return result
        except Exception as e:
            logger.error(f"Health check '{name}' failed: {e}")
            return HealthCheckResult(
                name=name,
                status=HealthStatus.UNHEALTHY,
                latency_ms=(time.perf_counter() - start) * 1000,
                message=str(e),
            )

    async def run_all(
        self,
        timeout: float = 10.0,
    ) -> HealthReport:
        """
        Run all registered health checks.

        Args:
            timeout: Maximum time to wait for all checks

        Returns:
            HealthReport with aggregated results
        """
        tasks = [
            self.run_check(name)
            for name in self._checks
        ]

        try:
            results = await asyncio.wait_for(
                asyncio.gather(*tasks, return_exceptions=True),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            results = [
                HealthCheckResult(
                    name=name,
                    status=HealthStatus.UNHEALTHY,
                    message="Health check timed out",
                )
                for name in self._checks
            ]

        # Process results
        check_results = []
        for result in results:
            if isinstance(result, Exception):
                check_results.append(HealthCheckResult(
                    name="unknown",
                    status=HealthStatus.UNHEALTHY,
                    message=str(result),
                ))
            else:
                check_results.append(result)

        # Determine overall status
        overall_status = self._calculate_overall_status(check_results)

        return HealthReport(
            status=overall_status,
            checks=check_results,
        )

    def _calculate_overall_status(
        self,
        results: List[HealthCheckResult],
    ) -> HealthStatus:
        """Calculate overall health status from individual checks."""
        if not results:
            return HealthStatus.UNKNOWN

        has_unhealthy = False
        has_degraded = False

        for result in results:
            check_config = self._checks.get(result.name, {})
            is_critical = check_config.get("critical", True)

            if result.status == HealthStatus.UNHEALTHY:
                if is_critical:
                    has_unhealthy = True
                else:
                    has_degraded = True
            elif result.status == HealthStatus.DEGRADED:
                has_degraded = True

        if has_unhealthy:
            return HealthStatus.UNHEALTHY
        if has_degraded:
            return HealthStatus.DEGRADED
        return HealthStatus.HEALTHY


# ============== Built-in Health Checks ==============

async def check_database() -> HealthCheckResult:
    """Check database connectivity and performance."""
    try:
        from tortoise import Tortoise

        start = time.perf_counter()
        conn = Tortoise.get_connection("default")
        await conn.execute_query("SELECT 1")
        latency = (time.perf_counter() - start) * 1000

        # Get connection pool stats if available
        details = {}
        try:
            # This depends on the database driver
            details["pool_size"] = getattr(conn, "_pool_size", "unknown")
        except Exception:
            pass

        status = HealthStatus.HEALTHY
        if latency > 500:
            status = HealthStatus.DEGRADED

        return HealthCheckResult(
            name="database",
            status=status,
            latency_ms=latency,
            message="Database is responsive",
            details=details,
        )
    except Exception as e:
        return HealthCheckResult(
            name="database",
            status=HealthStatus.UNHEALTHY,
            message=f"Database check failed: {e}",
        )


async def check_redis() -> HealthCheckResult:
    """Check Redis connectivity."""
    try:
        import redis.asyncio as redis
        from app.core.settings_factory import get_settings

        settings = get_settings()
        r = redis.from_url(settings.celery_broker_url)

        start = time.perf_counter()
        await r.ping()
        latency = (time.perf_counter() - start) * 1000

        # Get Redis info
        info = await r.info("server")
        details = {
            "redis_version": info.get("redis_version"),
            "connected_clients": info.get("connected_clients"),
        }

        await r.close()

        status = HealthStatus.HEALTHY
        if latency > 100:
            status = HealthStatus.DEGRADED

        return HealthCheckResult(
            name="redis",
            status=status,
            latency_ms=latency,
            message="Redis is responsive",
            details=details,
        )
    except Exception as e:
        return HealthCheckResult(
            name="redis",
            status=HealthStatus.UNHEALTHY,
            message=f"Redis check failed: {e}",
        )


async def check_rabbitmq() -> HealthCheckResult:
    """Check RabbitMQ connectivity."""
    try:
        from app.core.settings_factory import get_settings

        settings = get_settings()

        if not getattr(settings, "rabbitmq_enabled", False):
            return HealthCheckResult(
                name="rabbitmq",
                status=HealthStatus.HEALTHY,
                message="RabbitMQ is disabled",
                details={"enabled": False},
            )

        import aio_pika

        start = time.perf_counter()
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)
        latency = (time.perf_counter() - start) * 1000

        await connection.close()

        return HealthCheckResult(
            name="rabbitmq",
            status=HealthStatus.HEALTHY,
            latency_ms=latency,
            message="RabbitMQ is responsive",
        )
    except Exception as e:
        return HealthCheckResult(
            name="rabbitmq",
            status=HealthStatus.UNHEALTHY,
            message=f"RabbitMQ check failed: {e}",
        )


async def check_kafka() -> HealthCheckResult:
    """Check Kafka connectivity."""
    try:
        from app.core.settings_factory import get_settings

        settings = get_settings()

        if not getattr(settings, "kafka_enabled", False):
            return HealthCheckResult(
                name="kafka",
                status=HealthStatus.HEALTHY,
                message="Kafka is disabled",
                details={"enabled": False},
            )

        from aiokafka import AIOKafkaProducer

        start = time.perf_counter()
        producer = AIOKafkaProducer(
            bootstrap_servers=settings.kafka_bootstrap_servers,
        )
        await producer.start()
        latency = (time.perf_counter() - start) * 1000

        await producer.stop()

        return HealthCheckResult(
            name="kafka",
            status=HealthStatus.HEALTHY,
            latency_ms=latency,
            message="Kafka is responsive",
        )
    except Exception as e:
        return HealthCheckResult(
            name="kafka",
            status=HealthStatus.UNHEALTHY,
            message=f"Kafka check failed: {e}",
        )


async def check_disk() -> HealthCheckResult:
    """Check disk space."""
    try:
        disk = psutil.disk_usage("/")
        percent_used = disk.percent

        status = HealthStatus.HEALTHY
        if percent_used > 95:
            status = HealthStatus.UNHEALTHY
        elif percent_used > 80:
            status = HealthStatus.DEGRADED

        return HealthCheckResult(
            name="disk",
            status=status,
            message=f"Disk usage: {percent_used}%",
            details={
                "total_gb": round(disk.total / (1024**3), 2),
                "used_gb": round(disk.used / (1024**3), 2),
                "free_gb": round(disk.free / (1024**3), 2),
                "percent_used": percent_used,
            },
        )
    except Exception as e:
        return HealthCheckResult(
            name="disk",
            status=HealthStatus.UNKNOWN,
            message=f"Disk check failed: {e}",
        )


async def check_memory() -> HealthCheckResult:
    """Check memory usage."""
    try:
        memory = psutil.virtual_memory()
        percent_used = memory.percent

        status = HealthStatus.HEALTHY
        if percent_used > 95:
            status = HealthStatus.UNHEALTHY
        elif percent_used > 80:
            status = HealthStatus.DEGRADED

        return HealthCheckResult(
            name="memory",
            status=status,
            message=f"Memory usage: {percent_used}%",
            details={
                "total_gb": round(memory.total / (1024**3), 2),
                "available_gb": round(memory.available / (1024**3), 2),
                "percent_used": percent_used,
            },
        )
    except Exception as e:
        return HealthCheckResult(
            name="memory",
            status=HealthStatus.UNKNOWN,
            message=f"Memory check failed: {e}",
        )


async def check_cpu() -> HealthCheckResult:
    """Check CPU usage."""
    try:
        cpu_percent = psutil.cpu_percent(interval=0.1)
        cpu_count = psutil.cpu_count()

        status = HealthStatus.HEALTHY
        if cpu_percent > 95:
            status = HealthStatus.UNHEALTHY
        elif cpu_percent > 80:
            status = HealthStatus.DEGRADED

        return HealthCheckResult(
            name="cpu",
            status=status,
            message=f"CPU usage: {cpu_percent}%",
            details={
                "percent_used": cpu_percent,
                "cpu_count": cpu_count,
            },
        )
    except Exception as e:
        return HealthCheckResult(
            name="cpu",
            status=HealthStatus.UNKNOWN,
            message=f"CPU check failed: {e}",
        )


async def check_external_api(
    name: str,
    url: str,
    timeout: float = 5.0,
) -> HealthCheckResult:
    """
    Check an external API endpoint.

    Args:
        name: Check name
        url: API URL to check
        timeout: Request timeout
    """
    try:
        import httpx

        async with httpx.AsyncClient(timeout=timeout) as client:
            start = time.perf_counter()
            response = await client.get(url)
            latency = (time.perf_counter() - start) * 1000

        status = HealthStatus.HEALTHY
        if response.status_code >= 500:
            status = HealthStatus.UNHEALTHY
        elif response.status_code >= 400:
            status = HealthStatus.DEGRADED
        elif latency > 2000:
            status = HealthStatus.DEGRADED

        return HealthCheckResult(
            name=name,
            status=status,
            latency_ms=latency,
            message=f"HTTP {response.status_code}",
            details={
                "status_code": response.status_code,
                "url": url,
            },
        )
    except Exception as e:
        return HealthCheckResult(
            name=name,
            status=HealthStatus.UNHEALTHY,
            message=f"External API check failed: {e}",
            details={"url": url},
        )


# ============== Default Health Checker ==============

def create_default_health_checker() -> HealthChecker:
    """
    Create a health checker with default checks registered.

    Returns:
        Configured HealthChecker instance
    """
    checker = HealthChecker()

    # Critical checks
    checker.register("database", check_database, critical=True)
    checker.register("redis", check_redis, critical=True)

    # Non-critical checks
    checker.register("rabbitmq", check_rabbitmq, critical=False)
    checker.register("kafka", check_kafka, critical=False)
    checker.register("disk", check_disk, critical=False)
    checker.register("memory", check_memory, critical=False)
    checker.register("cpu", check_cpu, critical=False)

    return checker


# Global health checker instance
health_checker = create_default_health_checker()


# ============== Kubernetes Probes ==============

async def liveness_check() -> HealthCheckResult:
    """
    Kubernetes liveness probe.

    Returns healthy if the application is running.
    Used to determine if the container should be restarted.
    """
    return HealthCheckResult(
        name="liveness",
        status=HealthStatus.HEALTHY,
        message="Application is alive",
    )


async def readiness_check() -> HealthCheckResult:
    """
    Kubernetes readiness probe.

    Returns healthy if the application can serve traffic.
    Checks critical dependencies only.
    """
    try:
        # Check database
        db_result = await check_database()
        if db_result.status == HealthStatus.UNHEALTHY:
            return HealthCheckResult(
                name="readiness",
                status=HealthStatus.UNHEALTHY,
                message="Database is not ready",
            )

        # Check Redis
        redis_result = await check_redis()
        if redis_result.status == HealthStatus.UNHEALTHY:
            return HealthCheckResult(
                name="readiness",
                status=HealthStatus.UNHEALTHY,
                message="Redis is not ready",
            )

        return HealthCheckResult(
            name="readiness",
            status=HealthStatus.HEALTHY,
            message="Application is ready to serve traffic",
        )
    except Exception as e:
        return HealthCheckResult(
            name="readiness",
            status=HealthStatus.UNHEALTHY,
            message=f"Readiness check failed: {e}",
        )


async def startup_check() -> HealthCheckResult:
    """
    Kubernetes startup probe.

    Returns healthy once the application has fully started.
    """
    return HealthCheckResult(
        name="startup",
        status=HealthStatus.HEALTHY,
        message="Application has started",
    )
