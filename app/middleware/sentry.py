# app/middleware/sentry.py
"""
Sentry middleware for request context enrichment.

Adds user, tenant, and request context to Sentry events.
"""

from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.custom_logger import get_logger
from app.core.sentry import (
    set_user_context,
    set_tenant_context,
    add_breadcrumb,
)

logger = get_logger(__name__)


class SentryContextMiddleware(BaseHTTPMiddleware):
    """
    Middleware to enrich Sentry events with request context.

    Automatically adds:
    - User information (if authenticated)
    - Tenant information
    - Request metadata as breadcrumbs
    """

    def __init__(
        self,
        app: ASGIApp,
        extract_user: bool = True,
        extract_tenant: bool = True,
    ):
        super().__init__(app)
        self.extract_user = extract_user
        self.extract_tenant = extract_tenant

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Add request breadcrumb
        add_breadcrumb(
            message=f"{request.method} {request.url.path}",
            category="http",
            level="info",
            data={
                "method": request.method,
                "path": request.url.path,
                "query": str(request.query_params),
            },
        )

        # Extract user context from request state (set by auth middleware)
        if self.extract_user:
            user = getattr(request.state, "user", None)
            if user:
                set_user_context(
                    user_id=getattr(user, "id", None),
                    email=getattr(user, "email", None),
                    username=getattr(user, "username", None),
                    ip_address=self._get_client_ip(request),
                )

        # Extract tenant context
        if self.extract_tenant:
            tenant = getattr(request.state, "tenant", None)
            if tenant:
                set_tenant_context(
                    tenant_id=getattr(tenant, "id", None),
                    tenant_name=getattr(tenant, "name", None),
                )
            else:
                # Try from header
                tenant_id = request.headers.get("X-Tenant-ID")
                if tenant_id:
                    set_tenant_context(tenant_id=int(tenant_id))

        # Process request
        response = await call_next(request)

        # Add response breadcrumb
        add_breadcrumb(
            message=f"Response {response.status_code}",
            category="http",
            level="info" if response.status_code < 400 else "warning",
            data={
                "status_code": response.status_code,
            },
        )

        return response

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


def setup_sentry_middleware(app) -> None:
    """
    Setup Sentry middleware on a FastAPI app.

    Call this after initializing Sentry.
    """
    from app.core.sentry import init_sentry

    if init_sentry():
        app.add_middleware(SentryContextMiddleware)
        logger.info("Sentry middleware configured")
