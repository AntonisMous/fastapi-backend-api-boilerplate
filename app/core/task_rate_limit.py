# app/core/task_rate_limit.py
"""
Task rate limiting for Celery tasks.

Limits how many tasks of a certain type can be running or queued,
preventing system overload and ensuring fair resource allocation.
"""

import functools
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Union

from app.core.custom_logger import get_logger

logger = get_logger(__name__)


@dataclass
class TaskRateLimitConfig:
    """Configuration for task rate limiting."""

    # Maximum concurrent executions
    max_concurrent: int = 10

    # Maximum tasks per time window
    max_per_window: int = 100

    # Time window in seconds
    window_seconds: int = 60

    # Per-tenant limits (if different from global)
    tenant_max_concurrent: Optional[int] = None
    tenant_max_per_window: Optional[int] = None

    # Behavior when limit is exceeded
    reject_on_limit: bool = True  # If False, queue the task
    retry_after_seconds: int = 60


# Default configurations for different task types
DEFAULT_TASK_LIMITS: Dict[str, TaskRateLimitConfig] = {
    "default": TaskRateLimitConfig(
        max_concurrent=10,
        max_per_window=100,
        window_seconds=60,
    ),
    "heavy": TaskRateLimitConfig(
        max_concurrent=2,
        max_per_window=10,
        window_seconds=300,
    ),
    "light": TaskRateLimitConfig(
        max_concurrent=50,
        max_per_window=1000,
        window_seconds=60,
    ),
}


class TaskRateLimiter:
    """
    Rate limiter for Celery tasks using Redis.
    """

    def __init__(
        self,
        redis_url: Optional[str] = None,
        prefix: str = "task_rate_limit",
    ):
        self.prefix = prefix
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

    def _get_redis_sync(self):
        """Get synchronous Redis connection (for Celery tasks)."""
        import redis
        from app.core.settings_factory import get_settings

        settings = get_settings()
        url = self._redis_url or settings.celery_broker_url
        return redis.from_url(url, decode_responses=True)

    def _concurrent_key(self, task_name: str, tenant_id: Optional[int] = None) -> str:
        """Get key for concurrent execution counter."""
        key = f"{self.prefix}:concurrent:{task_name}"
        if tenant_id:
            key += f":{tenant_id}"
        return key

    def _window_key(self, task_name: str, tenant_id: Optional[int] = None) -> str:
        """Get key for sliding window counter."""
        key = f"{self.prefix}:window:{task_name}"
        if tenant_id:
            key += f":{tenant_id}"
        return key

    async def check_limit(
        self,
        task_name: str,
        config: TaskRateLimitConfig,
        tenant_id: Optional[int] = None,
    ) -> tuple[bool, Optional[str]]:
        """
        Check if a task can be executed.

        Returns:
            Tuple of (allowed, reason) - reason is None if allowed
        """
        redis = await self._get_redis()

        # Check concurrent limit
        concurrent_key = self._concurrent_key(task_name, tenant_id)
        current_concurrent = await redis.get(concurrent_key)
        current_concurrent = int(current_concurrent) if current_concurrent else 0

        max_concurrent = (
            config.tenant_max_concurrent if tenant_id and config.tenant_max_concurrent
            else config.max_concurrent
        )

        if current_concurrent >= max_concurrent:
            return False, f"Max concurrent limit ({max_concurrent}) exceeded"

        # Check sliding window limit
        window_key = self._window_key(task_name, tenant_id)
        now = time.time()
        window_start = now - config.window_seconds

        # Remove old entries and count current
        await redis.zremrangebyscore(window_key, 0, window_start)
        window_count = await redis.zcard(window_key)

        max_per_window = (
            config.tenant_max_per_window if tenant_id and config.tenant_max_per_window
            else config.max_per_window
        )

        if window_count >= max_per_window:
            return False, f"Window limit ({max_per_window}/{config.window_seconds}s) exceeded"

        return True, None

    def check_limit_sync(
        self,
        task_name: str,
        config: TaskRateLimitConfig,
        tenant_id: Optional[int] = None,
    ) -> tuple[bool, Optional[str]]:
        """Synchronous version of check_limit for Celery tasks."""
        redis = self._get_redis_sync()

        # Check concurrent limit
        concurrent_key = self._concurrent_key(task_name, tenant_id)
        current_concurrent = redis.get(concurrent_key)
        current_concurrent = int(current_concurrent) if current_concurrent else 0

        max_concurrent = (
            config.tenant_max_concurrent if tenant_id and config.tenant_max_concurrent
            else config.max_concurrent
        )

        if current_concurrent >= max_concurrent:
            return False, f"Max concurrent limit ({max_concurrent}) exceeded"

        # Check sliding window
        window_key = self._window_key(task_name, tenant_id)
        now = time.time()
        window_start = now - config.window_seconds

        redis.zremrangebyscore(window_key, 0, window_start)
        window_count = redis.zcard(window_key)

        max_per_window = (
            config.tenant_max_per_window if tenant_id and config.tenant_max_per_window
            else config.max_per_window
        )

        if window_count >= max_per_window:
            return False, f"Window limit ({max_per_window}/{config.window_seconds}s) exceeded"

        return True, None

    async def acquire(
        self,
        task_name: str,
        task_id: str,
        config: TaskRateLimitConfig,
        tenant_id: Optional[int] = None,
    ) -> bool:
        """
        Acquire a rate limit slot.

        Returns True if acquired, False if limit exceeded.
        """
        allowed, reason = await self.check_limit(task_name, config, tenant_id)

        if not allowed:
            logger.warning(
                f"Task rate limit exceeded: {reason}",
                extra={"task_name": task_name, "tenant_id": tenant_id},
            )
            return False

        redis = await self._get_redis()

        # Increment concurrent counter
        concurrent_key = self._concurrent_key(task_name, tenant_id)
        await redis.incr(concurrent_key)
        await redis.expire(concurrent_key, 3600)  # 1 hour max TTL

        # Add to sliding window
        window_key = self._window_key(task_name, tenant_id)
        now = time.time()
        await redis.zadd(window_key, {task_id: now})
        await redis.expire(window_key, config.window_seconds * 2)

        return True

    def acquire_sync(
        self,
        task_name: str,
        task_id: str,
        config: TaskRateLimitConfig,
        tenant_id: Optional[int] = None,
    ) -> bool:
        """Synchronous version of acquire for Celery tasks."""
        allowed, reason = self.check_limit_sync(task_name, config, tenant_id)

        if not allowed:
            logger.warning(
                f"Task rate limit exceeded: {reason}",
                extra={"task_name": task_name, "tenant_id": tenant_id},
            )
            return False

        redis = self._get_redis_sync()

        concurrent_key = self._concurrent_key(task_name, tenant_id)
        redis.incr(concurrent_key)
        redis.expire(concurrent_key, 3600)

        window_key = self._window_key(task_name, tenant_id)
        now = time.time()
        redis.zadd(window_key, {task_id: now})
        redis.expire(window_key, config.window_seconds * 2)

        return True

    async def release(
        self,
        task_name: str,
        task_id: str,
        tenant_id: Optional[int] = None,
    ) -> None:
        """Release a rate limit slot after task completion."""
        redis = await self._get_redis()

        # Decrement concurrent counter
        concurrent_key = self._concurrent_key(task_name, tenant_id)
        await redis.decr(concurrent_key)

        # Ensure counter doesn't go negative
        current = await redis.get(concurrent_key)
        if current and int(current) < 0:
            await redis.set(concurrent_key, 0)

    def release_sync(
        self,
        task_name: str,
        task_id: str,
        tenant_id: Optional[int] = None,
    ) -> None:
        """Synchronous version of release for Celery tasks."""
        redis = self._get_redis_sync()

        concurrent_key = self._concurrent_key(task_name, tenant_id)
        redis.decr(concurrent_key)

        current = redis.get(concurrent_key)
        if current and int(current) < 0:
            redis.set(concurrent_key, 0)

    async def get_stats(
        self,
        task_name: str,
        tenant_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get current rate limit statistics for a task."""
        redis = await self._get_redis()

        concurrent_key = self._concurrent_key(task_name, tenant_id)
        current_concurrent = await redis.get(concurrent_key)

        window_key = self._window_key(task_name, tenant_id)
        window_count = await redis.zcard(window_key)

        return {
            "task_name": task_name,
            "tenant_id": tenant_id,
            "current_concurrent": int(current_concurrent) if current_concurrent else 0,
            "window_count": window_count,
        }


# Global rate limiter instance
_rate_limiter: Optional[TaskRateLimiter] = None


def get_task_rate_limiter() -> TaskRateLimiter:
    """Get or create the task rate limiter."""
    global _rate_limiter

    if _rate_limiter is None:
        _rate_limiter = TaskRateLimiter()

    return _rate_limiter


def rate_limited_task(
    config: Union[TaskRateLimitConfig, str] = "default",
    tenant_id_param: str = "tenant_id",
):
    """
    Decorator to add rate limiting to a Celery task.

    Args:
        config: Rate limit configuration or preset name
        tenant_id_param: Name of the parameter containing tenant ID

    Example:
        @rate_limited_task(TaskRateLimitConfig(max_concurrent=5))
        @logged_task(celery_app, name="my_task")
        async def my_task(self, tenant_id: int, data: dict):
            ...

        @rate_limited_task("heavy")  # Use preset
        @logged_task(celery_app, name="heavy_task")
        async def heavy_task(self, ...):
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(self, *args, **kwargs):
            task_id = self.request.id
            task_name = self.name

            # Get tenant ID from kwargs
            tenant_id = kwargs.get(tenant_id_param)

            # Get configuration
            if isinstance(config, str):
                rate_config = DEFAULT_TASK_LIMITS.get(config, DEFAULT_TASK_LIMITS["default"])
            else:
                rate_config = config

            limiter = get_task_rate_limiter()

            # Try to acquire slot
            if not limiter.acquire_sync(task_name, task_id, rate_config, tenant_id):
                if rate_config.reject_on_limit:
                    raise TaskRateLimitExceeded(
                        f"Rate limit exceeded for task {task_name}",
                        retry_after=rate_config.retry_after_seconds,
                    )
                else:
                    # Retry after delay
                    raise self.retry(
                        countdown=rate_config.retry_after_seconds,
                        exc=TaskRateLimitExceeded("Rate limit exceeded, retrying"),
                    )

            try:
                return func(self, *args, **kwargs)
            finally:
                # Release slot
                limiter.release_sync(task_name, task_id, tenant_id)

        return wrapper

    return decorator


class TaskRateLimitExceeded(Exception):
    """Exception raised when task rate limit is exceeded."""

    def __init__(self, message: str, retry_after: int = 60):
        self.message = message
        self.retry_after = retry_after
        super().__init__(message)
