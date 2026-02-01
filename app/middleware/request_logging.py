# app/middleware/request_logging.py
"""
Request/Response logging middleware.

Logs detailed information about HTTP requests and responses for
debugging, auditing, and monitoring purposes.
"""

import json
import time
import uuid
from typing import Callable, List, Optional, Set

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.custom_logger import get_logger
from app.core.context import set_correlation_id

logger = get_logger(__name__)

# Sensitive headers that should be masked in logs
SENSITIVE_HEADERS: Set[str] = {
    "authorization",
    "x-api-key",
    "cookie",
    "set-cookie",
    "x-auth-token",
}

# Sensitive body fields that should be masked
SENSITIVE_FIELDS: Set[str] = {
    "password",
    "token",
    "secret",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "credit_card",
    "card_number",
    "cvv",
    "ssn",
}


def mask_sensitive_data(data: dict, sensitive_fields: Set[str] = SENSITIVE_FIELDS) -> dict:
    """Recursively mask sensitive fields in a dictionary."""
    if not isinstance(data, dict):
        return data

    masked = {}
    for key, value in data.items():
        key_lower = key.lower()

        if any(field in key_lower for field in sensitive_fields):
            masked[key] = "[REDACTED]"
        elif isinstance(value, dict):
            masked[key] = mask_sensitive_data(value, sensitive_fields)
        elif isinstance(value, list):
            masked[key] = [
                mask_sensitive_data(item, sensitive_fields) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            masked[key] = value

    return masked


def mask_headers(headers: dict) -> dict:
    """Mask sensitive headers."""
    masked = {}
    for key, value in headers.items():
        if key.lower() in SENSITIVE_HEADERS:
            masked[key] = "[REDACTED]"
        else:
            masked[key] = value
    return masked


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """
    Middleware to log HTTP requests and responses.

    Features:
    - Logs request method, path, headers, and body
    - Logs response status, duration, and body
    - Masks sensitive data in logs
    - Adds correlation ID for request tracing
    """

    def __init__(
        self,
        app: ASGIApp,
        log_request_body: bool = True,
        log_response_body: bool = False,
        max_body_length: int = 10000,
        exclude_paths: List[str] = None,
        log_level: str = "INFO",
    ):
        """
        Initialize request logging middleware.

        Args:
            app: ASGI application
            log_request_body: Whether to log request bodies
            log_response_body: Whether to log response bodies
            max_body_length: Maximum body length to log
            exclude_paths: Paths to exclude from logging
            log_level: Log level for request logs
        """
        super().__init__(app)
        self.log_request_body = log_request_body
        self.log_response_body = log_response_body
        self.max_body_length = max_body_length
        self.exclude_paths = exclude_paths or [
            "/health",
            "/healthz",
            "/readyz",
            "/livez",
            "/metrics",
        ]
        self.log_level = log_level.upper()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Skip excluded paths
        if any(request.url.path.startswith(path) for path in self.exclude_paths):
            return await call_next(request)

        # Generate or get correlation ID
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        set_correlation_id(correlation_id)

        # Start timing
        start_time = time.time()

        # Log request
        await self._log_request(request, correlation_id)

        # Process request
        try:
            response = await call_next(request)
        except Exception as e:
            # Log error
            duration = time.time() - start_time
            self._log_error(request, e, duration, correlation_id)
            raise

        # Calculate duration
        duration = time.time() - start_time

        # Log response
        response = await self._log_response(
            request,
            response,
            duration,
            correlation_id,
        )

        # Add correlation ID to response
        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Response-Time"] = f"{duration:.3f}s"

        return response

    async def _log_request(self, request: Request, correlation_id: str) -> None:
        """Log request details."""
        # Get client IP
        client_ip = self._get_client_ip(request)

        # Prepare log data
        log_data = {
            "event": "http_request",
            "correlation_id": correlation_id,
            "method": request.method,
            "path": request.url.path,
            "query_params": dict(request.query_params),
            "client_ip": client_ip,
            "user_agent": request.headers.get("User-Agent", ""),
            "content_type": request.headers.get("Content-Type", ""),
            "content_length": request.headers.get("Content-Length", 0),
        }

        # Add masked headers
        log_data["headers"] = mask_headers(dict(request.headers))

        # Add request body if enabled
        if self.log_request_body and request.method in {"POST", "PUT", "PATCH"}:
            try:
                body = await request.body()
                if body:
                    body_str = body.decode("utf-8", errors="replace")
                    if len(body_str) > self.max_body_length:
                        body_str = body_str[:self.max_body_length] + "...[truncated]"

                    # Try to parse as JSON and mask sensitive fields
                    try:
                        body_json = json.loads(body_str)
                        log_data["body"] = mask_sensitive_data(body_json)
                    except json.JSONDecodeError:
                        log_data["body"] = body_str
            except Exception as e:
                log_data["body_error"] = str(e)

        self._log(log_data)

    async def _log_response(
        self,
        request: Request,
        response: Response,
        duration: float,
        correlation_id: str,
    ) -> Response:
        """Log response details."""
        log_data = {
            "event": "http_response",
            "correlation_id": correlation_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": int(duration * 1000),
            "content_type": response.headers.get("Content-Type", ""),
        }

        # Add response body if enabled
        if self.log_response_body:
            response_body = b""
            async for chunk in response.body_iterator:
                response_body += chunk

            if response_body:
                body_str = response_body.decode("utf-8", errors="replace")
                if len(body_str) > self.max_body_length:
                    body_str = body_str[:self.max_body_length] + "...[truncated]"

                try:
                    body_json = json.loads(body_str)
                    log_data["response_body"] = mask_sensitive_data(body_json)
                except json.JSONDecodeError:
                    log_data["response_body"] = body_str

            # Reconstruct response
            return Response(
                content=response_body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        self._log(log_data)
        return response

    def _log_error(
        self,
        request: Request,
        error: Exception,
        duration: float,
        correlation_id: str,
    ) -> None:
        """Log error details."""
        log_data = {
            "event": "http_error",
            "correlation_id": correlation_id,
            "method": request.method,
            "path": request.url.path,
            "duration_ms": int(duration * 1000),
            "error_type": type(error).__name__,
            "error_message": str(error),
        }

        logger.error("HTTP request error", extra=log_data)

    def _log(self, data: dict) -> None:
        """Log data at configured level."""
        message = f"{data.get('method', '')} {data.get('path', '')}"

        if self.log_level == "DEBUG":
            logger.debug(message, extra=data)
        else:
            logger.info(message, extra=data)

    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP from request."""
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()

        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip

        if request.client:
            return request.client.host

        return ""
