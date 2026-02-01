# app/middleware/ip_filter.py
"""
IP filtering middleware.
"""

import logging
from typing import Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse

from app.features.ip_filter.service import IPFilterService

logger = logging.getLogger(__name__)


class IPFilterMiddleware(BaseHTTPMiddleware):
    """
    Middleware to enforce IP allow/block rules.

    Checks the client IP against configured rules and blocks requests
    from blocked IPs or IPs not in the allowlist.
    """

    def __init__(
        self,
        app,
        enabled: bool = True,
        exempt_paths: Optional[list[str]] = None,
    ):
        super().__init__(app)
        self.enabled = enabled
        self.exempt_paths = exempt_paths or ["/health", "/livez", "/readyz"]

    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP from request, handling proxies."""
        # Check for forwarded headers
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()

        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip

        if request.client:
            return request.client.host

        return "unknown"

    def _is_exempt_path(self, path: str) -> bool:
        """Check if path is exempt from IP filtering."""
        return any(path.startswith(exempt) for exempt in self.exempt_paths)

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        if not self.enabled:
            return await call_next(request)

        # Skip exempt paths
        if self._is_exempt_path(request.url.path):
            return await call_next(request)

        # Get client IP
        client_ip = self._get_client_ip(request)

        # Get tenant ID if available (from auth middleware)
        tenant_id = getattr(request.state, "tenant_id", None)

        # Check IP against rules
        is_allowed, reason = await IPFilterService.check_ip(client_ip, tenant_id)

        if not is_allowed:
            logger.warning(f"Blocked request from IP {client_ip}: {reason}")
            return JSONResponse(
                status_code=403,
                content={
                    "success": False,
                    "error": "Access denied",
                    "detail": reason or "Your IP address is not allowed",
                },
            )

        return await call_next(request)
