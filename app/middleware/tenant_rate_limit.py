# app/middleware/tenant_rate_limit.py
"""
Tenant-aware rate limiting middleware.

Provides per-tenant rate limits in addition to global rate limits,
ensuring fair resource allocation in multi-tenant applications.
"""

import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp

from app.core.custom_logger import get_logger

logger = get_logger(__name__)


@dataclass
class TenantRateLimitConfig:
    """Configuration for tenant-specific rate limits."""

    # Default limits for all tenants
    default_requests_per_minute: int = 100
    default_requests_per_hour: int = 1000

    # Burst allowance (extra requests allowed in short bursts)
    burst_multiplier: float = 1.5

    # Custom limits per tier (tenant.tier -> limits)
    tier_limits: Dict[str, Dict[str, int]] = None

    # Header name for tenant identification
    tenant_header: str = "X-Tenant-ID"

    # Paths to exclude from rate limiting
    exclude_paths: List[str] = None

    def __post_init__(self):
        self.tier_limits = self.tier_limits or {
            "free": {
                "requests_per_minute": 60,
                "requests_per_hour": 500,
            },
            "basic": {
                "requests_per_minute": 120,
                "requests_per_hour": 2000,
            },
            "premium": {
                "requests_per_minute": 300,
                "requests_per_hour": 10000,
            },
            "enterprise": {
                "requests_per_minute": 1000,
                "requests_per_hour": 50000,
            },
        }
        self.exclude_paths = self.exclude_paths or [
            "/health",
            "/healthz",
            "/metrics",
        ]


class TenantRateLimiter:
    """
    Redis-based rate limiter with tenant awareness.
    """

    def __init__(
        self,
        config: Optional[TenantRateLimitConfig] = None,
        redis_url: Optional[str] = None,
    ):
        self.config = config or TenantRateLimitConfig()
        self._redis_url = redis_url
        self._redis = None

    async def _get_redis(self):
        """Get or create Redis connection."""
        if self._redis is None:
            import redis.asyncio as aioredis
            from app.core.settings_factory import get_settings

            settings = get_settings()
            url = self._redis_url or settings.celery_broker_url
            self._redis = aioredis.from_url(url, decode_responses=True)

        return self._redis

    def _minute_key(self, tenant_id: str) -> str:
        """Get Redis key for minute rate limit."""
        minute = int(time.time() / 60)
        return f"rate_limit:tenant:{tenant_id}:minute:{minute}"

    def _hour_key(self, tenant_id: str) -> str:
        """Get Redis key for hourly rate limit."""
        hour = int(time.time() / 3600)
        return f"rate_limit:tenant:{tenant_id}:hour:{hour}"

    async def check_rate_limit(
        self,
        tenant_id: str,
        tier: str = "default",
    ) -> Tuple[bool, Dict[str, int]]:
        """
        Check if request is within rate limits.

        Args:
            tenant_id: The tenant identifier
            tier: The tenant's tier for limit lookup

        Returns:
            Tuple of (allowed, limit_info)
        """
        redis = await self._get_redis()

        # Get limits for tier
        limits = self.config.tier_limits.get(tier, {})
        rpm_limit = limits.get(
            "requests_per_minute",
            self.config.default_requests_per_minute,
        )
        rph_limit = limits.get(
            "requests_per_hour",
            self.config.default_requests_per_hour,
        )

        # Apply burst multiplier
        rpm_burst = int(rpm_limit * self.config.burst_multiplier)

        # Check minute limit
        minute_key = self._minute_key(tenant_id)
        minute_count = await redis.incr(minute_key)
        if minute_count == 1:
            await redis.expire(minute_key, 60)

        # Check hour limit
        hour_key = self._hour_key(tenant_id)
        hour_count = await redis.incr(hour_key)
        if hour_count == 1:
            await redis.expire(hour_key, 3600)

        limit_info = {
            "minute_limit": rpm_limit,
            "minute_remaining": max(0, rpm_limit - minute_count),
            "minute_count": minute_count,
            "hour_limit": rph_limit,
            "hour_remaining": max(0, rph_limit - hour_count),
            "hour_count": hour_count,
        }

        # Check limits
        if minute_count > rpm_burst:
            logger.warning(
                f"Tenant {tenant_id} exceeded minute rate limit",
                extra={"tenant_id": tenant_id, **limit_info},
            )
            return False, limit_info

        if hour_count > rph_limit:
            logger.warning(
                f"Tenant {tenant_id} exceeded hourly rate limit",
                extra={"tenant_id": tenant_id, **limit_info},
            )
            return False, limit_info

        return True, limit_info

    async def get_tenant_usage(self, tenant_id: str) -> Dict[str, int]:
        """Get current usage for a tenant."""
        redis = await self._get_redis()

        minute_key = self._minute_key(tenant_id)
        hour_key = self._hour_key(tenant_id)

        minute_count = await redis.get(minute_key)
        hour_count = await redis.get(hour_key)

        return {
            "minute_count": int(minute_count) if minute_count else 0,
            "hour_count": int(hour_count) if hour_count else 0,
        }


class TenantRateLimitMiddleware(BaseHTTPMiddleware):
    """
    Middleware for tenant-aware rate limiting.

    Features:
    - Per-tenant rate limits
    - Tier-based limit configuration
    - Proper rate limit headers in responses
    - Graceful handling of unknown tenants
    """

    def __init__(
        self,
        app: ASGIApp,
        config: Optional[TenantRateLimitConfig] = None,
        get_tenant_tier: Optional[Callable[[str], str]] = None,
    ):
        """
        Initialize tenant rate limit middleware.

        Args:
            app: ASGI application
            config: Rate limit configuration
            get_tenant_tier: Function to get tenant's tier (async supported)
        """
        super().__init__(app)
        self.config = config or TenantRateLimitConfig()
        self.limiter = TenantRateLimiter(config=self.config)
        self.get_tenant_tier = get_tenant_tier or (lambda _: "default")

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Skip excluded paths
        if any(
            request.url.path.startswith(path)
            for path in self.config.exclude_paths
        ):
            return await call_next(request)

        # Get tenant ID from header
        tenant_id = request.headers.get(self.config.tenant_header)

        if not tenant_id:
            # No tenant context - use IP-based limiting or skip
            return await call_next(request)

        # Get tenant tier
        tier = self.get_tenant_tier(tenant_id)
        if asyncio.iscoroutine(tier):
            tier = await tier

        # Check rate limit
        allowed, limit_info = await self.limiter.check_rate_limit(tenant_id, tier)

        if not allowed:
            return self._rate_limit_response(limit_info)

        # Process request
        response = await call_next(request)

        # Add rate limit headers
        response.headers["X-RateLimit-Limit"] = str(limit_info["minute_limit"])
        response.headers["X-RateLimit-Remaining"] = str(limit_info["minute_remaining"])
        response.headers["X-RateLimit-Reset"] = str(int(time.time() / 60 + 1) * 60)

        return response

    def _rate_limit_response(self, limit_info: Dict[str, int]) -> Response:
        """Create rate limit exceeded response."""
        # Calculate retry-after (seconds until next minute)
        retry_after = 60 - (int(time.time()) % 60)

        return JSONResponse(
            status_code=429,
            content={
                "error": "rate_limit_exceeded",
                "message": "Too many requests. Please slow down.",
                "limit_info": {
                    "requests_per_minute": limit_info["minute_limit"],
                    "requests_per_hour": limit_info["hour_limit"],
                    "current_minute": limit_info["minute_count"],
                    "current_hour": limit_info["hour_count"],
                },
                "retry_after": retry_after,
            },
            headers={
                "Retry-After": str(retry_after),
                "X-RateLimit-Limit": str(limit_info["minute_limit"]),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(int(time.time() / 60 + 1) * 60),
            },
        )


# Import asyncio for tier coroutine check
import asyncio


async def get_tenant_tier_from_db(tenant_id: str) -> str:
    """
    Example function to get tenant tier from database.

    Override this with your actual tenant tier lookup logic.
    """
    try:
        from app.features.tenants.model import Tenant

        tenant = await Tenant.get_or_none(id=int(tenant_id))
        if tenant:
            # Assuming tenant has a 'tier' or 'plan' field
            return getattr(tenant, "tier", "default") or "default"
    except Exception as e:
        logger.warning(f"Failed to get tenant tier: {e}")

    return "default"
