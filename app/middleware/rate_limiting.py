# app/middleware/rate_limiting.py
"""
Rate limiting middleware.

This module provides middleware for limiting request rates.
"""

import time
from typing import Dict, Optional, Tuple

from fastapi import FastAPI, Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.settings_factory import get_settings
from app.core.custom_logger import get_logger
from app.core.exceptions import RateLimitExceededException

logger = get_logger(__name__)
settings = get_settings()


class RateLimiter:
    """
    Simple in-memory rate limiter.

    Limits the number of requests from a client within a time window.
    """

    def __init__(self, requests_limit: int = 100, window_seconds: int = 60):
        """
        Initialize the rate limiter.

        Args:
            requests_limit: Maximum number of requests allowed in the window
            window_seconds: Time window in seconds
        """
        self.requests_limit = requests_limit
        self.window_seconds = window_seconds
        self.requests: Dict[str, list] = {}

    def _clean_old_requests(self, key: str) -> None:
        """
        Remove requests older than the window.

        Args:
            key: The client identifier
        """
        current_time = time.time()
        self.requests[key] = [
            req_time
            for req_time in self.requests[key]
            if current_time - req_time < self.window_seconds
        ]

    def is_rate_limited(self, key: str) -> Tuple[bool, Optional[float]]:
        """
        Check if the key is the rate is limited.

        Args:
            key: The client identifier

        Returns:
            Tuple[bool, Optional[float]]: (is_limited, reset_time)
        """
        current_time = time.time()

        if key not in self.requests:
            self.requests[key] = [current_time]
            return False, None

        self._clean_old_requests(key)

        # Add current request
        self.requests[key].append(current_time)

        # Check if the rate is limited
        if len(self.requests[key]) > self.requests_limit:
            oldest_request = min(self.requests[key])
            reset_time = oldest_request + self.window_seconds
            return True, reset_time

        return False, None


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Middleware for rate limiting requests.

    Limits the number of requests from a single client IP
    within a specified time window.
    """

    def __init__(
        self, app: FastAPI, requests_limit: int = 100, window_seconds: int = 60
    ):
        """
        Initialize the middleware.

        Args:
            app: The FastAPI application
            requests_limit: Maximum number of requests allowed in the window
            window_seconds: Time window in seconds
        """
        super().__init__(app)
        self.rate_limiter = RateLimiter(
            requests_limit=requests_limit, window_seconds=window_seconds
        )

    async def dispatch(self, request: Request, call_next):
        """
        Process the request and check rate limits.

        Args:
            request: The incoming request
            call_next: The next middleware or route handler

        Returns:
            Response: The response from the next handler

        Raises:
            RateLimitExceededException: If the rate limit is exceeded
        """
        # Get client IP (X-Forwarded-For if behind proxy, else client.host)
        client_ip = (
            request.headers.get("X-Forwarded-For", request.client.host)
            .split(",")[0]
            .strip()
        )

        # Check if the rate is limited
        is_limited, reset_time = self.rate_limiter.is_rate_limited(client_ip)

        if is_limited:
            retry_after = int(reset_time - time.time())
            retry_after = max(0, retry_after)  # Ensure non-negative value

            logger.warning(f"Rate limit exceeded for IP: {client_ip}")
            raise RateLimitExceededException(retry_after=retry_after)

        # Process the request
        return await call_next(request)


def add_rate_limit_middleware(app: FastAPI) -> None:
    """
    Add rate limiting middleware to FastAPI app.

    Uses settings from application configuration.

    Args:
        app: The FastAPI application
    """
    app.add_middleware(
        RateLimitMiddleware,
        requests_limit=settings.rate_limit_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )
