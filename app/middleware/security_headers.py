# app/middleware/security_headers.py
"""
Security headers middleware.

Adds essential security headers to all responses to protect against
common web vulnerabilities like XSS, clickjacking, and MIME sniffing.
"""

import logging
from dataclasses import dataclass, field
from typing import Optional

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

logger = logging.getLogger(__name__)


@dataclass
class SecurityHeadersConfig:
    """Configuration for security headers."""

    # Content Security Policy
    csp_enabled: bool = True
    csp_directives: dict = field(default_factory=lambda: {
        "default-src": "'self'",
        "script-src": "'self'",
        "style-src": "'self' 'unsafe-inline'",
        "img-src": "'self' data: https:",
        "font-src": "'self'",
        "connect-src": "'self'",
        "frame-ancestors": "'none'",
        "form-action": "'self'",
        "base-uri": "'self'",
        "object-src": "'none'",
    })
    csp_report_only: bool = False
    csp_report_uri: Optional[str] = None

    # HTTP Strict Transport Security
    hsts_enabled: bool = True
    hsts_max_age: int = 31536000  # 1 year
    hsts_include_subdomains: bool = True
    hsts_preload: bool = False

    # X-Frame-Options (legacy, use CSP frame-ancestors instead)
    x_frame_options: str = "DENY"  # DENY, SAMEORIGIN, or None to disable

    # X-Content-Type-Options
    x_content_type_options: bool = True  # nosniff

    # X-XSS-Protection (legacy, modern browsers use CSP)
    x_xss_protection: bool = True

    # Referrer-Policy
    referrer_policy: str = "strict-origin-when-cross-origin"

    # Permissions-Policy (formerly Feature-Policy)
    permissions_policy_enabled: bool = True
    permissions_policy: dict = field(default_factory=lambda: {
        "accelerometer": "()",
        "camera": "()",
        "geolocation": "()",
        "gyroscope": "()",
        "magnetometer": "()",
        "microphone": "()",
        "payment": "()",
        "usb": "()",
    })

    # Cross-Origin headers
    cross_origin_embedder_policy: Optional[str] = None  # require-corp, credentialless
    cross_origin_opener_policy: Optional[str] = "same-origin"
    cross_origin_resource_policy: Optional[str] = "same-origin"

    # Cache-Control for sensitive responses
    cache_control: Optional[str] = "no-store, max-age=0"

    # Clear-Site-Data header paths (for logout endpoints)
    clear_site_data_paths: list = field(default_factory=list)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Middleware that adds security headers to all responses.

    Implements OWASP security header recommendations.
    """

    def __init__(self, app, config: Optional[SecurityHeadersConfig] = None):
        super().__init__(app)
        self.config = config or SecurityHeadersConfig()

    def _build_csp_header(self) -> str:
        """Build the Content-Security-Policy header value."""
        directives = []
        for directive, value in self.config.csp_directives.items():
            directives.append(f"{directive} {value}")

        if self.config.csp_report_uri:
            directives.append(f"report-uri {self.config.csp_report_uri}")

        return "; ".join(directives)

    def _build_hsts_header(self) -> str:
        """Build the Strict-Transport-Security header value."""
        parts = [f"max-age={self.config.hsts_max_age}"]

        if self.config.hsts_include_subdomains:
            parts.append("includeSubDomains")

        if self.config.hsts_preload:
            parts.append("preload")

        return "; ".join(parts)

    def _build_permissions_policy_header(self) -> str:
        """Build the Permissions-Policy header value."""
        policies = []
        for feature, allowlist in self.config.permissions_policy.items():
            policies.append(f"{feature}={allowlist}")
        return ", ".join(policies)

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        response = await call_next(request)

        # Content Security Policy
        if self.config.csp_enabled:
            csp_header = "Content-Security-Policy"
            if self.config.csp_report_only:
                csp_header = "Content-Security-Policy-Report-Only"
            response.headers[csp_header] = self._build_csp_header()

        # HTTP Strict Transport Security
        if self.config.hsts_enabled:
            response.headers["Strict-Transport-Security"] = self._build_hsts_header()

        # X-Frame-Options
        if self.config.x_frame_options:
            response.headers["X-Frame-Options"] = self.config.x_frame_options

        # X-Content-Type-Options
        if self.config.x_content_type_options:
            response.headers["X-Content-Type-Options"] = "nosniff"

        # X-XSS-Protection
        if self.config.x_xss_protection:
            response.headers["X-XSS-Protection"] = "1; mode=block"

        # Referrer-Policy
        if self.config.referrer_policy:
            response.headers["Referrer-Policy"] = self.config.referrer_policy

        # Permissions-Policy
        if self.config.permissions_policy_enabled:
            response.headers["Permissions-Policy"] = self._build_permissions_policy_header()

        # Cross-Origin headers
        if self.config.cross_origin_embedder_policy:
            response.headers["Cross-Origin-Embedder-Policy"] = self.config.cross_origin_embedder_policy

        if self.config.cross_origin_opener_policy:
            response.headers["Cross-Origin-Opener-Policy"] = self.config.cross_origin_opener_policy

        if self.config.cross_origin_resource_policy:
            response.headers["Cross-Origin-Resource-Policy"] = self.config.cross_origin_resource_policy

        # Cache-Control for API responses
        if self.config.cache_control and "Cache-Control" not in response.headers:
            response.headers["Cache-Control"] = self.config.cache_control

        # Clear-Site-Data for logout endpoints
        if request.url.path in self.config.clear_site_data_paths:
            response.headers["Clear-Site-Data"] = '"cache", "cookies", "storage"'

        return response


# Pre-configured security profiles

def get_strict_config() -> SecurityHeadersConfig:
    """Get a strict security configuration for production."""
    return SecurityHeadersConfig(
        csp_enabled=True,
        hsts_enabled=True,
        hsts_preload=True,
        x_frame_options="DENY",
        cross_origin_opener_policy="same-origin",
        cross_origin_resource_policy="same-origin",
    )


def get_api_config() -> SecurityHeadersConfig:
    """Get security configuration optimized for API-only services."""
    return SecurityHeadersConfig(
        csp_enabled=False,  # Not needed for JSON APIs
        hsts_enabled=True,
        x_frame_options="DENY",
        referrer_policy="no-referrer",
        permissions_policy_enabled=False,  # Not needed for APIs
        cache_control="no-store, no-cache, must-revalidate",
    )


def get_relaxed_config() -> SecurityHeadersConfig:
    """Get a relaxed configuration for development."""
    return SecurityHeadersConfig(
        csp_enabled=False,
        hsts_enabled=False,
        x_frame_options=None,
        cache_control=None,
    )
