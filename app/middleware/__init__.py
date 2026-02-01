# app/middleware/__init__.py
"""
Application middleware for request processing.

This module provides various middleware components:
- Rate limiting (global and per-tenant)
- Request/response logging
- Response compression
- Tracing and correlation IDs
- Idempotency key handling
- Error handling
- Prometheus metrics
"""

from app.middleware.rate_limiting import RateLimitMiddleware
from app.middleware.correlation import CorrelationMiddleware
from app.middleware.error_handlers import add_exception_handlers
from app.middleware.metrics import MetricsMiddleware

# Optional middleware (check if tracing is available)
try:
    from app.middleware.tracing import (
        TracingMiddleware,
        TraceContextMiddleware,
        setup_tracing_middleware,
    )
except ImportError:
    TracingMiddleware = None
    TraceContextMiddleware = None
    setup_tracing_middleware = None

from app.middleware.idempotency import (
    IdempotencyMiddleware,
    idempotent,
    IDEMPOTENCY_KEY_HEADER,
)

from app.middleware.request_logging import (
    RequestLoggingMiddleware,
    mask_sensitive_data,
    mask_headers,
)

from app.middleware.compression import (
    CompressionMiddleware,
    COMPRESSIBLE_TYPES,
)

from app.middleware.tenant_rate_limit import (
    TenantRateLimitMiddleware,
    TenantRateLimiter,
    TenantRateLimitConfig,
    get_tenant_tier_from_db,
)

__all__ = [
    # Core middleware
    "RateLimitMiddleware",
    "CorrelationMiddleware",
    "MetricsMiddleware",
    "add_exception_handlers",
    # Tracing
    "TracingMiddleware",
    "TraceContextMiddleware",
    "setup_tracing_middleware",
    # Idempotency
    "IdempotencyMiddleware",
    "idempotent",
    "IDEMPOTENCY_KEY_HEADER",
    # Request logging
    "RequestLoggingMiddleware",
    "mask_sensitive_data",
    "mask_headers",
    # Compression
    "CompressionMiddleware",
    "COMPRESSIBLE_TYPES",
    # Tenant rate limiting
    "TenantRateLimitMiddleware",
    "TenantRateLimiter",
    "TenantRateLimitConfig",
    "get_tenant_tier_from_db",
]
