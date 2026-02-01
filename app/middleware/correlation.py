# app/middleware/correlation.py
"""
Correlation ID middleware with request/response logging.

This module provides middleware for tracking requests with correlation IDs
and logging detailed request/response information.
"""

import time
import uuid
from typing import Callable

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.context import set_correlation_id
from app.core.custom_logger import get_logger

logger = get_logger(__name__)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """
    Middleware to handle correlation IDs and request logging.

    - Extracts correlation ID from request header (or generates one)
    - Stores it in context for use in all log messages
    - Logs detailed request/response information
    - Adds the correlation ID to the response headers
    """

    def __init__(self, app: FastAPI, header_name: str = "X-Correlation-ID") -> None:
        super().__init__(app)
        self.header_name = header_name

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Get or generate correlation ID
        correlation_id = request.headers.get(self.header_name) or str(uuid.uuid4())

        # Store in thread-local context
        set_correlation_id(correlation_id)

        # Capture request details
        method = request.method
        path = request.url.path
        query = str(request.query_params) if request.query_params else ""
        client_ip = self._get_client_ip(request)
        user_agent = request.headers.get("User-Agent", "Unknown")

        # Log incoming request
        logger.info(
            f"Request started: {method} {path}",
            extra={
                "event": "request_started",
                "method": method,
                "path": path,
                "query": query,
                "client_ip": client_ip,
                "user_agent": user_agent,
            },
        )

        # Track response time
        start_time = time.perf_counter()

        try:
            response = await call_next(request)
            status_code = response.status_code
            error = None
        except Exception as exc:
            status_code = 500
            error = str(exc)
            logger.exception(
                f"Request failed: {method} {path}",
                extra={
                    "event": "request_failed",
                    "method": method,
                    "path": path,
                    "error": error,
                },
            )
            raise

        # Calculate response time
        response_time_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # Log completed request
        log_level = "warning" if status_code >= 400 else "info"
        getattr(logger, log_level)(
            f"Request completed: {method} {path} - {status_code} ({response_time_ms}ms)",
            extra={
                "event": "request_completed",
                "method": method,
                "path": path,
                "status_code": status_code,
                "response_time_ms": response_time_ms,
                "client_ip": client_ip,
            },
        )

        # Add correlation ID and timing to response headers
        response.headers[self.header_name] = correlation_id
        response.headers["X-Response-Time"] = f"{response_time_ms}ms"

        return response

    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP from request, considering proxy headers."""
        # Check for forwarded headers (behind proxy/load balancer)
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            # Take the first IP in the chain (original client)
            return forwarded_for.split(",")[0].strip()

        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip

        # Fall back to direct client IP
        if request.client:
            return request.client.host

        return "unknown"


def add_correlation_id_middleware(app: FastAPI) -> None:
    """
    Register the Correlation ID middleware with the FastAPI app.
    """
    app.add_middleware(CorrelationIdMiddleware)
