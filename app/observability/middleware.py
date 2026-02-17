# app/observability/middleware.py
"""
Observability middleware for automatic metrics and profiling.

Integrates tracing, metrics, and profiling into the request lifecycle.
"""

import logging
import time
from typing import Callable, Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.observability.metrics import (
    track_request,
    track_request_in_progress,
)
from app.observability.profiling import (
    request_profiler,
    slow_query_detector,
)
from app.observability.tracing import (
    add_span_attributes,
    get_current_trace_id,
)

logger = logging.getLogger(__name__)


class ObservabilityMiddleware(BaseHTTPMiddleware):
    """
    Middleware that integrates observability features.

    Automatically:
    - Tracks request metrics (count, latency)
    - Profiles slow requests
    - Adds trace context to responses
    - Records tenant/user context for metrics
    """

    def __init__(
        self,
        app: ASGIApp,
        enable_metrics: bool = True,
        enable_profiling: bool = True,
        exclude_paths: Optional[list[str]] = None,
    ):
        super().__init__(app)
        self.enable_metrics = enable_metrics
        self.enable_profiling = enable_profiling
        self.exclude_paths = exclude_paths or [
            "/health",
            "/ready",
            "/live",
            "/metrics",
            "/prometheus",
            "/docs",
            "/openapi.json",
            "/redoc",
        ]

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Skip excluded paths
        if self._should_skip(request.url.path):
            return await call_next(request)

        start_time = time.perf_counter()

        # Get context
        tenant_id = self._get_tenant_id(request)
        endpoint = self._normalize_endpoint(request.url.path)

        # Track request in progress
        if self.enable_metrics:
            with track_request_in_progress(request.method, endpoint):
                response = await self._process_request(
                    request, call_next, start_time, tenant_id, endpoint
                )
        else:
            response = await self._process_request(
                request, call_next, start_time, tenant_id, endpoint
            )

        return response

    async def _process_request(
        self,
        request: Request,
        call_next: Callable,
        start_time: float,
        tenant_id: str,
        endpoint: str,
    ) -> Response:
        """Process the request with observability tracking."""
        response = None
        status_code = 500

        try:
            # Profile the request if enabled
            if self.enable_profiling:
                async with request_profiler.profile_request(request):
                    response = await call_next(request)
            else:
                response = await call_next(request)

            status_code = response.status_code

        except Exception as e:
            logger.exception(f"Request failed: {e}")
            raise
        finally:
            duration = time.perf_counter() - start_time

            # Track metrics
            if self.enable_metrics:
                track_request(
                    method=request.method,
                    endpoint=endpoint,
                    status_code=status_code,
                    duration=duration,
                    tenant_id=tenant_id,
                )

            # Add trace context to span
            add_span_attributes({
                "http.status_code": status_code,
                "http.duration_ms": duration * 1000,
                "tenant.id": tenant_id,
            })

        # Add trace ID to response headers
        if response:
            trace_id = get_current_trace_id()
            if trace_id:
                response.headers["X-Trace-ID"] = trace_id

        return response

    def _should_skip(self, path: str) -> bool:
        """Check if path should skip observability."""
        return any(path.startswith(excluded) for excluded in self.exclude_paths)

    def _get_tenant_id(self, request: Request) -> str:
        """Extract tenant ID from request."""
        # Try header first
        tenant_id = request.headers.get("X-Tenant-ID")
        if tenant_id:
            return tenant_id

        # Try state (set by auth middleware)
        if hasattr(request.state, "tenant_id"):
            return str(request.state.tenant_id)

        return "unknown"

    def _normalize_endpoint(self, path: str) -> str:
        """
        Normalize endpoint for metrics grouping.

        Replaces dynamic path parameters with placeholders.
        e.g., /users/123 -> /users/{id}
        """
        parts = path.split("/")
        normalized = []

        for part in parts:
            if not part:
                continue
            # Replace numeric IDs with placeholder
            if part.isdigit():
                normalized.append("{id}")
            # Replace UUIDs with placeholder
            elif self._is_uuid(part):
                normalized.append("{uuid}")
            else:
                normalized.append(part)

        return "/" + "/".join(normalized) if normalized else "/"

    def _is_uuid(self, value: str) -> bool:
        """Check if value looks like a UUID."""
        if len(value) != 36:
            return False
        parts = value.split("-")
        return len(parts) == 5 and all(
            len(p) in (8, 4, 4, 4, 12) for p in parts
        )


class DatabaseQueryTracker:
    """
    Context manager for tracking database query metrics.

    Usage:
        async with DatabaseQueryTracker("SELECT", "users") as tracker:
            result = await db.execute(query)
            tracker.set_row_count(len(result))
    """

    def __init__(
        self,
        operation: str,
        table: str,
        tenant_id: str = "unknown",
    ):
        self.operation = operation
        self.table = table
        self.tenant_id = tenant_id
        self.start_time = 0
        self.row_count = 0
        self.query = ""

    def set_query(self, query: str) -> None:
        """Set the query string for slow query logging."""
        self.query = query

    def set_row_count(self, count: int) -> None:
        """Set the number of rows affected/returned."""
        self.row_count = count

    async def __aenter__(self):
        self.start_time = time.perf_counter()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        duration_ms = (time.perf_counter() - self.start_time) * 1000

        # Record to slow query detector
        slow_query = slow_query_detector.record_query(
            query=self.query,
            duration_ms=duration_ms,
            table=self.table,
            operation=self.operation,
        )

        # Record to current request profile if available
        profile_ctx = request_profiler.get_current_profile()
        if profile_ctx:
            profile_ctx.record_db_query(duration_ms, slow_query)


def setup_observability(app, settings=None):
    """
    Setup observability for a FastAPI application.

    Args:
        app: FastAPI application instance
        settings: Application settings (optional)
    """
    from app.observability.tracing import init_tracing
    from app.observability.metrics import set_app_info

    if settings is None:
        from app.core.settings_factory import get_settings
        settings = get_settings()

    # Initialize tracing
    init_tracing(app)

    # Set application info metrics
    set_app_info(
        version=getattr(settings, "app_version", "1.0.0"),
        environment=getattr(settings, "environment", "development"),
    )

    # Add observability middleware
    app.add_middleware(
        ObservabilityMiddleware,
        enable_metrics=True,
        enable_profiling=getattr(settings, "profiling_enabled", True),
    )

    logger.info("Observability setup complete")
