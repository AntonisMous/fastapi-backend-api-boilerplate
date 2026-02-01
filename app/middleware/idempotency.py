# app/middleware/idempotency.py
"""
Idempotency middleware for FastAPI.

Automatically handles idempotency keys for POST/PUT/PATCH requests.
"""

import json
from typing import Callable, List, Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from app.core.custom_logger import get_logger
from app.core.idempotency import (
    acquire_idempotency_lock,
    check_idempotency,
    release_idempotency_lock,
    save_idempotent_response,
)

logger = get_logger(__name__)

# Header name for idempotency key
IDEMPOTENCY_KEY_HEADER = "X-Idempotency-Key"

# Methods that support idempotency
IDEMPOTENT_METHODS = {"POST", "PUT", "PATCH"}


class IdempotencyMiddleware(BaseHTTPMiddleware):
    """
    Middleware to handle idempotency keys for API requests.

    Features:
    - Checks for cached responses using idempotency key
    - Prevents duplicate processing using locks
    - Caches successful responses for future identical requests
    """

    def __init__(
        self,
        app: ASGIApp,
        header_name: str = IDEMPOTENCY_KEY_HEADER,
        methods: List[str] = None,
        exclude_paths: List[str] = None,
        ttl_hours: int = 24,
        required: bool = False,
    ):
        """
        Initialize idempotency middleware.

        Args:
            app: ASGI application
            header_name: Name of the idempotency key header
            methods: HTTP methods to apply idempotency to
            exclude_paths: Paths to exclude from idempotency handling
            ttl_hours: TTL for cached responses
            required: If True, require idempotency key for specified methods
        """
        super().__init__(app)
        self.header_name = header_name
        self.methods = set(methods or IDEMPOTENT_METHODS)
        self.exclude_paths = exclude_paths or ["/health", "/metrics"]
        self.ttl_hours = ttl_hours
        self.required = required

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Skip if method doesn't require idempotency
        if request.method not in self.methods:
            return await call_next(request)

        # Skip excluded paths
        if any(request.url.path.startswith(path) for path in self.exclude_paths):
            return await call_next(request)

        # Get idempotency key from header
        idempotency_key = request.headers.get(self.header_name)

        if not idempotency_key:
            if self.required:
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": "idempotency_key_required",
                        "message": f"The {self.header_name} header is required for this request",
                    },
                )
            # If not required, process normally
            return await call_next(request)

        # Add tenant/user context to key for isolation
        tenant_id = request.headers.get("X-Tenant-ID", "")
        full_key = f"{tenant_id}:{idempotency_key}"

        # Check if we have a cached response
        is_duplicate, cached_response = await check_idempotency(full_key)

        if is_duplicate and cached_response:
            logger.info(
                f"Returning cached response for idempotency key: {idempotency_key}",
                extra={
                    "idempotency_key": idempotency_key,
                    "path": request.url.path,
                },
            )

            response = JSONResponse(
                status_code=cached_response["status_code"],
                content=cached_response["body"],
            )
            response.headers["X-Idempotent-Replayed"] = "true"
            response.headers["X-Idempotent-Cached-At"] = cached_response.get("cached_at", "")

            return response

        # Try to acquire lock
        if not await acquire_idempotency_lock(full_key):
            # Another request is processing with this key
            return JSONResponse(
                status_code=409,
                content={
                    "error": "idempotency_conflict",
                    "message": "A request with this idempotency key is already being processed",
                },
            )

        try:
            # Process the request
            response = await call_next(request)

            # Read response body for caching
            response_body = b""
            async for chunk in response.body_iterator:
                response_body += chunk

            # Parse response body
            try:
                body_json = json.loads(response_body)
            except json.JSONDecodeError:
                body_json = response_body.decode("utf-8", errors="replace")

            # Only cache successful responses (2xx)
            if 200 <= response.status_code < 300:
                await save_idempotent_response(
                    idempotency_key=full_key,
                    status_code=response.status_code,
                    body=body_json,
                    headers=dict(response.headers),
                    ttl_hours=self.ttl_hours,
                )

            # Reconstruct response
            return Response(
                content=response_body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        finally:
            # Always release the lock
            await release_idempotency_lock(full_key)


def idempotent(ttl_hours: int = 24):
    """
    Decorator to mark an endpoint as idempotent.

    This is useful for explicitly marking endpoints that should
    support idempotency without using the middleware.

    Args:
        ttl_hours: Cache TTL in hours

    Example:
        @app.post("/orders")
        @idempotent(ttl_hours=48)
        async def create_order(request: Request, data: OrderCreate):
            ...
    """
    def decorator(func: Callable) -> Callable:
        import functools

        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            # Find the Request object in args/kwargs
            request = None
            for arg in args:
                if isinstance(arg, Request):
                    request = arg
                    break

            if not request:
                request = kwargs.get("request")

            if not request:
                # No request object, just call the function
                return await func(*args, **kwargs)

            idempotency_key = request.headers.get(IDEMPOTENCY_KEY_HEADER)

            if not idempotency_key:
                return await func(*args, **kwargs)

            tenant_id = request.headers.get("X-Tenant-ID", "")
            full_key = f"{tenant_id}:{idempotency_key}"

            # Check cache
            is_duplicate, cached = await check_idempotency(full_key)

            if is_duplicate and cached:
                response = JSONResponse(
                    status_code=cached["status_code"],
                    content=cached["body"],
                )
                response.headers["X-Idempotent-Replayed"] = "true"
                return response

            # Acquire lock
            if not await acquire_idempotency_lock(full_key):
                return JSONResponse(
                    status_code=409,
                    content={"error": "Request already processing"},
                )

            try:
                result = await func(*args, **kwargs)

                # Cache the result
                if isinstance(result, Response):
                    body = result.body
                    try:
                        body = json.loads(body)
                    except (json.JSONDecodeError, TypeError):
                        body = body.decode() if isinstance(body, bytes) else str(body)

                    await save_idempotent_response(
                        idempotency_key=full_key,
                        status_code=result.status_code,
                        body=body,
                        ttl_hours=ttl_hours,
                    )
                elif isinstance(result, dict):
                    await save_idempotent_response(
                        idempotency_key=full_key,
                        status_code=200,
                        body=result,
                        ttl_hours=ttl_hours,
                    )

                return result

            finally:
                await release_idempotency_lock(full_key)

        return wrapper

    return decorator
