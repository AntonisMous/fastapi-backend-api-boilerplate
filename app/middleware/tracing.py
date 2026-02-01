# app/middleware/tracing.py
"""
Tracing middleware for FastAPI.

Adds trace context to requests and enriches spans with request/response data.
"""

import time
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.custom_logger import get_logger
from app.core.tracing import (
    add_span_attributes,
    get_current_span,
    get_current_trace_id,
    get_current_span_id,
)

logger = get_logger(__name__)


class TracingMiddleware(BaseHTTPMiddleware):
    """
    Middleware to enrich traces with request/response information.

    Works alongside OpenTelemetry's FastAPI instrumentation to add
    custom attributes and headers.
    """

    def __init__(
        self,
        app: ASGIApp,
        header_name: str = "X-Trace-ID",
        span_id_header: str = "X-Span-ID",
        exclude_paths: list = None,
    ):
        super().__init__(app)
        self.header_name = header_name
        self.span_id_header = span_id_header
        self.exclude_paths = exclude_paths or [
            "/health",
            "/healthz",
            "/readyz",
            "/livez",
            "/metrics",
        ]

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Skip tracing for excluded paths
        if any(request.url.path.startswith(path) for path in self.exclude_paths):
            return await call_next(request)

        start_time = time.time()

        # Get trace context
        trace_id = get_current_trace_id()
        span_id = get_current_span_id()

        # Add custom attributes to span
        span = get_current_span()
        if span:
            # Request attributes
            add_span_attributes({
                "http.client_ip": self._get_client_ip(request),
                "http.request_id": request.headers.get("X-Request-ID", ""),
                "http.user_agent": request.headers.get("User-Agent", ""),
            })

            # Tenant context if available
            tenant_id = request.headers.get("X-Tenant-ID")
            if tenant_id:
                add_span_attributes({"tenant.id": tenant_id})

            # User context if available (from auth headers)
            user_id = getattr(request.state, "user_id", None)
            if user_id:
                add_span_attributes({"user.id": str(user_id)})

        # Process request
        response = await call_next(request)

        # Calculate duration
        duration = time.time() - start_time

        # Add response attributes
        if span:
            add_span_attributes({
                "http.response_time_ms": int(duration * 1000),
                "http.response_content_length": response.headers.get("content-length", 0),
            })

        # Add trace ID headers to response
        if trace_id:
            response.headers[self.header_name] = trace_id
        if span_id:
            response.headers[self.span_id_header] = span_id

        return response

    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP from request headers."""
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()

        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip

        if request.client:
            return request.client.host

        return ""


class TraceContextMiddleware:
    """
    ASGI middleware to propagate trace context through the application.

    This is useful for injecting trace IDs into the context for logging.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Extract trace ID and add to scope
        trace_id = get_current_trace_id()
        if trace_id:
            scope["state"] = scope.get("state", {})
            scope["state"]["trace_id"] = trace_id

        await self.app(scope, receive, send)


def setup_tracing_middleware(app) -> None:
    """
    Setup tracing middleware on a FastAPI app.

    Args:
        app: FastAPI application instance
    """
    from app.core.settings_factory import get_settings

    settings = get_settings()

    if settings.otel_enabled:
        from app.core.tracing import init_tracing, instrument_fastapi, instrument_all

        # Initialize tracing
        if init_tracing():
            # Instrument FastAPI
            instrument_fastapi(app)

            # Instrument other libraries
            instrument_all()

            # Add custom middleware
            app.add_middleware(TracingMiddleware)
            app.add_middleware(TraceContextMiddleware)

            logger.info("Tracing middleware configured")
