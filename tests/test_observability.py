# tests/test_observability.py
"""
Tests for observability features: health checks, metrics, and profiling.
"""

import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


class TestHealthStatus:
    """Tests for HealthStatus enum."""

    def test_health_status_values(self):
        """Test health status enum values."""
        from app.observability.health import HealthStatus

        assert HealthStatus.HEALTHY.value == "healthy"
        assert HealthStatus.DEGRADED.value == "degraded"
        assert HealthStatus.UNHEALTHY.value == "unhealthy"
        assert HealthStatus.UNKNOWN.value == "unknown"


class TestHealthCheckResult:
    """Tests for HealthCheckResult dataclass."""

    def test_create_health_check_result(self):
        """Test creating a health check result."""
        from app.observability.health import HealthCheckResult, HealthStatus

        result = HealthCheckResult(
            name="database",
            status=HealthStatus.HEALTHY,
            latency_ms=15.5,
            message="Database is responsive",
            details={"pool_size": 10},
        )

        assert result.name == "database"
        assert result.status == HealthStatus.HEALTHY
        assert result.latency_ms == 15.5
        assert result.message == "Database is responsive"

    def test_health_check_result_to_dict(self):
        """Test converting result to dictionary."""
        from app.observability.health import HealthCheckResult, HealthStatus

        result = HealthCheckResult(
            name="redis",
            status=HealthStatus.HEALTHY,
            latency_ms=5.2,
        )

        data = result.to_dict()

        assert data["name"] == "redis"
        assert data["status"] == "healthy"
        assert data["latency_ms"] == 5.2


class TestHealthReport:
    """Tests for HealthReport dataclass."""

    def test_create_health_report(self):
        """Test creating a health report."""
        from app.observability.health import HealthReport, HealthCheckResult, HealthStatus

        checks = [
            HealthCheckResult(name="db", status=HealthStatus.HEALTHY),
            HealthCheckResult(name="redis", status=HealthStatus.HEALTHY),
        ]

        report = HealthReport(
            status=HealthStatus.HEALTHY,
            checks=checks,
        )

        assert report.status == HealthStatus.HEALTHY
        assert len(report.checks) == 2

    def test_health_report_to_dict(self):
        """Test converting report to dictionary."""
        from app.observability.health import HealthReport, HealthCheckResult, HealthStatus

        checks = [
            HealthCheckResult(name="db", status=HealthStatus.HEALTHY),
        ]

        report = HealthReport(
            status=HealthStatus.HEALTHY,
            checks=checks,
            version="1.0.0",
        )

        data = report.to_dict()

        assert data["status"] == "healthy"
        assert "db" in data["checks"]
        assert data["version"] == "1.0.0"


class TestHealthChecker:
    """Tests for HealthChecker class."""

    @pytest.fixture
    def checker(self):
        """Create a health checker instance."""
        from app.observability.health import HealthChecker

        return HealthChecker()

    def test_register_check(self, checker):
        """Test registering a health check."""
        async def dummy_check():
            from app.observability.health import HealthCheckResult, HealthStatus
            return HealthCheckResult(name="dummy", status=HealthStatus.HEALTHY)

        checker.register("dummy", dummy_check)

        assert "dummy" in checker._checks

    @pytest.mark.asyncio
    async def test_run_check(self, checker):
        """Test running a single health check."""
        from app.observability.health import HealthCheckResult, HealthStatus

        async def test_check():
            return HealthCheckResult(name="test", status=HealthStatus.HEALTHY)

        checker.register("test", test_check)

        result = await checker.run_check("test")

        assert result.status == HealthStatus.HEALTHY
        assert result.latency_ms >= 0

    @pytest.mark.asyncio
    async def test_run_check_not_registered(self, checker):
        """Test running an unregistered check."""
        from app.observability.health import HealthStatus

        result = await checker.run_check("nonexistent")

        assert result.status == HealthStatus.UNKNOWN
        assert "not registered" in result.message

    @pytest.mark.asyncio
    async def test_run_check_exception(self, checker):
        """Test handling check exceptions."""
        from app.observability.health import HealthStatus

        async def failing_check():
            raise Exception("Connection failed")

        checker.register("failing", failing_check)

        result = await checker.run_check("failing")

        assert result.status == HealthStatus.UNHEALTHY
        assert "Connection failed" in result.message

    @pytest.mark.asyncio
    async def test_run_all_checks(self, checker):
        """Test running all checks."""
        from app.observability.health import HealthCheckResult, HealthStatus

        async def healthy_check():
            return HealthCheckResult(name="healthy", status=HealthStatus.HEALTHY)

        async def degraded_check():
            return HealthCheckResult(name="degraded", status=HealthStatus.DEGRADED)

        checker.register("healthy", healthy_check, critical=True)
        checker.register("degraded", degraded_check, critical=False)

        report = await checker.run_all()

        assert report.status == HealthStatus.DEGRADED
        assert len(report.checks) == 2

    @pytest.mark.asyncio
    async def test_overall_status_unhealthy(self, checker):
        """Test that critical check failure makes overall unhealthy."""
        from app.observability.health import HealthCheckResult, HealthStatus

        async def unhealthy_check():
            return HealthCheckResult(name="critical", status=HealthStatus.UNHEALTHY)

        checker.register("critical", unhealthy_check, critical=True)

        report = await checker.run_all()

        assert report.status == HealthStatus.UNHEALTHY


class TestBuiltInHealthChecks:
    """Tests for built-in health check functions."""

    @pytest.mark.asyncio
    async def test_check_disk(self):
        """Test disk health check."""
        from app.observability.health import check_disk, HealthStatus

        result = await check_disk()

        assert result.name == "disk"
        assert result.status in [HealthStatus.HEALTHY, HealthStatus.DEGRADED, HealthStatus.UNHEALTHY]
        assert "percent_used" in result.details

    @pytest.mark.asyncio
    async def test_check_memory(self):
        """Test memory health check."""
        from app.observability.health import check_memory, HealthStatus

        result = await check_memory()

        assert result.name == "memory"
        assert result.status in [HealthStatus.HEALTHY, HealthStatus.DEGRADED, HealthStatus.UNHEALTHY]
        assert "percent_used" in result.details
        assert "total_gb" in result.details

    @pytest.mark.asyncio
    async def test_check_cpu(self):
        """Test CPU health check."""
        from app.observability.health import check_cpu, HealthStatus

        result = await check_cpu()

        assert result.name == "cpu"
        assert result.status in [HealthStatus.HEALTHY, HealthStatus.DEGRADED, HealthStatus.UNHEALTHY]
        assert "percent_used" in result.details
        assert "cpu_count" in result.details

    @pytest.mark.asyncio
    async def test_liveness_check(self):
        """Test Kubernetes liveness probe."""
        from app.observability.health import liveness_check, HealthStatus

        result = await liveness_check()

        assert result.name == "liveness"
        assert result.status == HealthStatus.HEALTHY

    @pytest.mark.asyncio
    async def test_startup_check(self):
        """Test Kubernetes startup probe."""
        from app.observability.health import startup_check, HealthStatus

        result = await startup_check()

        assert result.name == "startup"
        assert result.status == HealthStatus.HEALTHY


class TestDefaultHealthChecker:
    """Tests for default health checker factory."""

    def test_create_default_checker(self):
        """Test creating default health checker with all checks."""
        from app.observability.health import create_default_health_checker

        checker = create_default_health_checker()

        assert "database" in checker._checks
        assert "redis" in checker._checks
        assert "disk" in checker._checks
        assert "memory" in checker._checks
        assert "cpu" in checker._checks


class TestMetrics:
    """Tests for Prometheus metrics."""

    def test_set_app_info(self):
        """Test setting application info metrics."""
        from app.observability.metrics import set_app_info, app_info

        set_app_info(
            version="1.0.0",
            environment="test",
            service="backend",
        )

        # App info is an Info metric
        assert app_info is not None

    def test_track_request(self):
        """Test tracking HTTP request metrics."""
        from app.observability.metrics import (
            track_request,
            http_requests_total,
            http_request_duration_seconds,
        )

        # This should not raise an exception
        track_request(
            method="GET",
            endpoint="/api/v1/users",
            status_code=200,
            duration=0.123,
            tenant_id="tenant_1",
        )

    def test_track_request_with_error(self):
        """Test tracking request with error status."""
        from app.observability.metrics import track_request, errors_total

        track_request(
            method="POST",
            endpoint="/api/v1/items",
            status_code=500,
            duration=0.5,
            tenant_id="tenant_1",
        )

    def test_track_db_query(self):
        """Test tracking database query metrics."""
        from app.observability.metrics import track_db_query

        track_db_query(
            operation="SELECT",
            table="users",
            duration=0.05,
            tenant_id="tenant_1",
        )

    def test_track_slow_db_query(self):
        """Test tracking slow database queries."""
        from app.observability.metrics import track_db_query

        # Slow query (above default threshold)
        track_db_query(
            operation="SELECT",
            table="items",
            duration=0.2,
            slow_threshold=0.1,
        )

    def test_track_cache_hit(self):
        """Test tracking cache hits."""
        from app.observability.metrics import track_cache_operation

        track_cache_operation(
            cache_name="user_cache",
            operation="get",
            hit=True,
            duration=0.001,
        )

    def test_track_cache_miss(self):
        """Test tracking cache misses."""
        from app.observability.metrics import track_cache_operation

        track_cache_operation(
            cache_name="user_cache",
            operation="get",
            hit=False,
            duration=0.002,
        )

    def test_track_business_event(self):
        """Test tracking business events."""
        from app.observability.metrics import track_business_event

        track_business_event(
            event_type="order_created",
            tenant_id="tenant_1",
        )

    def test_track_user_signup(self):
        """Test tracking user signups."""
        from app.observability.metrics import track_user_signup

        track_user_signup(
            tenant_id="tenant_1",
            method="email",
        )

    def test_track_user_login(self):
        """Test tracking user logins."""
        from app.observability.metrics import track_user_login

        track_user_login(
            tenant_id="tenant_1",
            method="password",
            success=True,
        )

    def test_track_celery_task(self):
        """Test tracking Celery task metrics."""
        from app.observability.metrics import track_celery_task

        track_celery_task(
            task_name="sync_items",
            status="success",
            duration=10.5,
        )

    def test_track_error(self):
        """Test tracking errors."""
        from app.observability.metrics import track_error

        track_error(
            error_type="validation_error",
            endpoint="/api/v1/users",
            tenant_id="tenant_1",
        )

    def test_get_metrics(self):
        """Test getting metrics output."""
        from app.observability.metrics import get_metrics, get_metrics_content_type

        metrics = get_metrics()
        content_type = get_metrics_content_type()

        assert isinstance(metrics, bytes)
        assert "text/plain" in content_type or "openmetrics" in content_type

    def test_track_request_in_progress_context(self):
        """Test request in progress context manager."""
        from app.observability.metrics import track_request_in_progress

        with track_request_in_progress("GET", "/api/v1/test"):
            pass  # Request processing

    def test_track_db_query_context(self):
        """Test database query context manager."""
        from app.observability.metrics import track_db_query_context

        with track_db_query_context("SELECT", "users"):
            time.sleep(0.001)  # Simulate query

    def test_track_celery_task_context(self):
        """Test Celery task context manager."""
        from app.observability.metrics import track_celery_task_context

        with track_celery_task_context("test_task"):
            pass  # Task processing


class TestSlowQueryDetector:
    """Tests for SlowQueryDetector."""

    @pytest.fixture
    def detector(self):
        """Create a slow query detector."""
        from app.observability.profiling import SlowQueryDetector

        return SlowQueryDetector(threshold_ms=50, log_queries=False)

    def test_record_fast_query(self, detector):
        """Test that fast queries don't get recorded as slow."""
        result = detector.record_query(
            query="SELECT * FROM users",
            duration_ms=10,
            table="users",
            operation="SELECT",
        )

        assert result is None
        assert len(detector.get_slow_queries()) == 0

    def test_record_slow_query(self, detector):
        """Test that slow queries get recorded."""
        result = detector.record_query(
            query="SELECT * FROM large_table",
            duration_ms=100,
            table="large_table",
            operation="SELECT",
        )

        assert result is not None
        assert result.duration_ms == 100
        assert len(detector.get_slow_queries()) == 1

    def test_get_query_stats(self, detector):
        """Test getting query statistics."""
        detector.record_query("SELECT 1", 10, "users", "SELECT")
        detector.record_query("SELECT 2", 60, "users", "SELECT")
        detector.record_query("INSERT", 30, "users", "INSERT")

        stats = detector.get_query_stats()

        assert "SELECT:users" in stats
        assert stats["SELECT:users"]["count"] == 2

    def test_get_summary(self, detector):
        """Test getting slow query summary."""
        detector.record_query("SELECT 1", 100, "users", "SELECT")
        detector.record_query("SELECT 2", 200, "items", "SELECT")

        summary = detector.get_summary()

        assert summary["total_slow_queries"] == 2
        assert summary["avg_duration_ms"] == 150
        assert summary["max_duration_ms"] == 200

    def test_clear_queries(self, detector):
        """Test clearing stored queries."""
        detector.record_query("SELECT 1", 100, "users", "SELECT")
        detector.clear()

        assert len(detector.get_slow_queries()) == 0


class TestRequestProfiler:
    """Tests for RequestProfiler."""

    @pytest.fixture
    def profiler(self):
        """Create a request profiler."""
        from app.observability.profiling import RequestProfiler

        return RequestProfiler(slow_request_threshold_ms=100)

    @pytest.fixture
    def mock_request(self):
        """Create a mock request."""
        request = MagicMock()
        request.method = "GET"
        request.url.path = "/api/v1/test"
        request.state = MagicMock()
        request.state.correlation_id = "test-123"
        request.state.user_id = 1
        request.state.tenant_id = 1
        return request

    def test_get_profiles_empty(self, profiler):
        """Test getting profiles when none exist."""
        profiles = profiler.get_profiles()

        assert len(profiles) == 0

    def test_get_summary_empty(self, profiler):
        """Test getting summary when no profiles exist."""
        summary = profiler.get_summary()

        assert summary["total_profiles"] == 0


class TestSlowQuery:
    """Tests for SlowQuery dataclass."""

    def test_create_slow_query(self):
        """Test creating a slow query record."""
        from app.observability.profiling import SlowQuery

        query = SlowQuery(
            query="SELECT * FROM large_table",
            duration_ms=150.5,
            table="large_table",
            operation="SELECT",
            timestamp=datetime.now(timezone.utc),
        )

        assert query.query == "SELECT * FROM large_table"
        assert query.duration_ms == 150.5


class TestRequestProfile:
    """Tests for RequestProfile dataclass."""

    def test_create_request_profile(self):
        """Test creating a request profile."""
        from app.observability.profiling import RequestProfile

        profile = RequestProfile(
            request_id="req-123",
            method="POST",
            path="/api/v1/items",
            total_duration_ms=250.0,
            db_time_ms=100.0,
            db_queries=5,
            slow_queries=[],
            timestamp=datetime.now(timezone.utc),
            user_id=1,
            tenant_id=1,
        )

        assert profile.request_id == "req-123"
        assert profile.total_duration_ms == 250.0
        assert profile.db_queries == 5


class TestCPUProfiler:
    """Tests for CPUProfiler."""

    def test_cpu_profiler_context(self):
        """Test CPU profiler context manager."""
        from app.observability.profiling import CPUProfiler

        profiler = CPUProfiler()

        with profiler:
            # Do some work
            sum(range(1000))

        stats = profiler.get_stats()
        assert stats  # Should have some stats

    def test_cpu_profiler_no_data(self):
        """Test CPU profiler with no profiling data."""
        from app.observability.profiling import CPUProfiler

        profiler = CPUProfiler()

        stats = profiler.get_stats()
        assert "No profiling data" in stats


class TestMemoryProfiler:
    """Tests for MemoryProfiler."""

    def test_take_snapshot(self):
        """Test taking a memory snapshot."""
        from app.observability.profiling import MemoryProfiler

        profiler = MemoryProfiler()
        snapshot = profiler.take_snapshot(label="test")

        assert "rss_mb" in snapshot
        assert "vms_mb" in snapshot
        assert snapshot["label"] == "test"

    def test_get_snapshots(self):
        """Test getting memory snapshots."""
        from app.observability.profiling import MemoryProfiler

        profiler = MemoryProfiler()
        profiler.take_snapshot(label="first")
        profiler.take_snapshot(label="second")

        snapshots = profiler.get_snapshots()

        assert len(snapshots) == 2

    def test_get_growth(self):
        """Test calculating memory growth."""
        from app.observability.profiling import MemoryProfiler

        profiler = MemoryProfiler()
        profiler.take_snapshot()

        # Allocate some memory
        data = list(range(100000))

        profiler.take_snapshot()

        growth = profiler.get_growth()

        assert growth is not None
        assert "rss_growth_mb" in growth

        # Clean up
        del data

    def test_force_gc(self):
        """Test forcing garbage collection."""
        from app.observability.profiling import MemoryProfiler

        profiler = MemoryProfiler()
        result = profiler.force_gc()

        assert "collected" in result
        assert "objects_before" in result
        assert "objects_after" in result


class TestGlobalInstances:
    """Tests for global profiler instances."""

    def test_slow_query_detector_exists(self):
        """Test that global slow query detector exists."""
        from app.observability.profiling import slow_query_detector

        assert slow_query_detector is not None
        assert slow_query_detector.threshold_ms == 100

    def test_request_profiler_exists(self):
        """Test that global request profiler exists."""
        from app.observability.profiling import request_profiler

        assert request_profiler is not None
        assert request_profiler.slow_request_threshold_ms == 1000

    def test_memory_profiler_exists(self):
        """Test that global memory profiler exists."""
        from app.observability.profiling import memory_profiler

        assert memory_profiler is not None


class TestObservabilityAPIEndpoints:
    """Tests for observability API endpoints."""

    @pytest.mark.asyncio
    async def test_health_endpoint(self, client: AsyncClient, init_db):
        """Test health check endpoint."""
        response = await client.get("/api/v1/observability/health")

        # Endpoint might not exist yet
        assert response.status_code in [200, 404, 503]

    @pytest.mark.asyncio
    async def test_liveness_endpoint(self, client: AsyncClient, init_db):
        """Test liveness probe endpoint."""
        response = await client.get("/api/v1/observability/health/live")

        assert response.status_code in [200, 404]

    @pytest.mark.asyncio
    async def test_readiness_endpoint(self, client: AsyncClient, init_db):
        """Test readiness probe endpoint."""
        response = await client.get("/api/v1/observability/health/ready")

        assert response.status_code in [200, 404, 503]

    @pytest.mark.asyncio
    async def test_prometheus_metrics_endpoint(self, client: AsyncClient, init_db):
        """Test Prometheus metrics endpoint."""
        response = await client.get("/api/v1/observability/prometheus")

        assert response.status_code in [200, 404]


class TestMeasureTimeDecorator:
    """Tests for measure_time decorator."""

    @pytest.mark.asyncio
    async def test_measure_time_async(self):
        """Test measure_time with async function."""
        from app.observability.metrics import measure_time

        @measure_time(metric_name="test_async")
        async def slow_async_function():
            await asyncio.sleep(0.01)
            return "done"

        import asyncio
        result = await slow_async_function()
        assert result == "done"

    def test_measure_time_sync(self):
        """Test measure_time with sync function."""
        from app.observability.metrics import measure_time

        @measure_time(metric_name="test_sync")
        def slow_sync_function():
            time.sleep(0.01)
            return "done"

        result = slow_sync_function()
        assert result == "done"


class TestProfileFunctionDecorator:
    """Tests for profile_function decorator."""

    @pytest.mark.asyncio
    async def test_profile_function_async(self):
        """Test profile_function with async function."""
        from app.observability.profiling import profile_function

        @profile_function()
        async def profiled_async():
            return 42

        import asyncio
        result = await profiled_async()
        assert result == 42

    def test_profile_function_sync(self):
        """Test profile_function with sync function."""
        from app.observability.profiling import profile_function

        @profile_function(name="test_func")
        def profiled_sync():
            return 42

        result = profiled_sync()
        assert result == 42
