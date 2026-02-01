# app/middleware/correlation.py
"""
Correlation ID middleware.

This module provides middleware for tracking requests with correlation IDs.
"""

import uuid
from typing import Callable

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.context import set_correlation_id
from app.core.custom_logger import get_logger

logger = get_logger(__name__)


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """
    Middleware to handle correlation IDs for request tracing.

    - Extracts correlation ID from request header (or generates one)
    - Stores it in context
    - Logs the request path and method with correlation ID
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

        # Log the incoming request
        logger.info(
            f"Incoming request: {request.method} {request.url.path} [correlation_id: {correlation_id}]"
        )

        try:
            # Process the request
            response = await call_next(request)
        except Exception:
            logger.exception(
                f"Unhandled exception for request: {request.method} {request.url.path} [correlation_id: {correlation_id}]"
            )
            raise

        # Add the correlation ID to the response headers
        response.headers[self.header_name] = correlation_id

        return response


def add_correlation_id_middleware(app: FastAPI) -> None:
    """
    Register the Correlation ID middleware with the FastAPI app.
    """
    app.add_middleware(CorrelationIdMiddleware)
