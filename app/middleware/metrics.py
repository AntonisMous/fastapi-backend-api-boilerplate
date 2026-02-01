# app/middleware/metrics.py
"""
Prometheus metrics middleware for HTTP request tracking.
"""

import time
from typing import Callable

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.routing import Match

from app.core.metrics import (
    HTTP_REQUEST_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_IN_PROGRESS,
)
from app.core.custom_logger import get_logger

logger = get_logger(__name__)


def get_route_path(request: Request) -> str:
    """
    Get the route path template for the request.

    Returns the path template (e.g., "/users/{user_id}") rather than
    the actual path (e.g., "/users/123") for better metric aggregation.
    """
    # Try to match against routes
    for route in request.app.routes:
        match, scope = route.matches(request.scope)
        if match == Match.FULL:
            return route.path

    # Fall back to actual path for unmatched routes
    return request.url.path


class PrometheusMiddleware(BaseHTTPMiddleware):
    """
    Middleware to collect Prometheus metrics for HTTP requests.

    Tracks:
    - Total request counts by method, endpoint, and status code
    - Request duration histogram
    - In-progress request gauge
    """

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Skip metrics for the metrics endpoint to avoid self-tracking
        if request.url.path.endswith("/metrics"):
            return await call_next(request)

        # Get method and path template
        method = request.method
        path = get_route_path(request)

        # Track in-progress requests
        HTTP_REQUESTS_IN_PROGRESS.labels(method=method, endpoint=path).inc()

        # Time the request
        start_time = time.time()

        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception as e:
            # Record 500 for unhandled exceptions
            status_code = 500
            duration = time.time() - start_time

            HTTP_REQUEST_TOTAL.labels(
                method=method,
                endpoint=path,
                status_code=status_code,
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=method,
                endpoint=path,
            ).observe(duration)

            raise
        finally:
            HTTP_REQUESTS_IN_PROGRESS.labels(method=method, endpoint=path).dec()

        # Record metrics
        duration = time.time() - start_time

        HTTP_REQUEST_TOTAL.labels(
            method=method,
            endpoint=path,
            status_code=status_code,
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=method,
            endpoint=path,
        ).observe(duration)

        return response


def add_metrics_middleware(app: FastAPI) -> None:
    """Add Prometheus metrics middleware to the FastAPI application."""
    app.add_middleware(PrometheusMiddleware)
