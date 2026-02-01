# app/core/task_cache.py
"""
Task result caching for idempotent Celery tasks.

Caches results for tasks with identical parameters to avoid
re-running within a configurable time window.
"""

import hashlib
import json
from datetime import timedelta
from typing import Any, Callable, Dict, Optional, Tuple, Type, Union

import redis

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings

logger = get_logger(__name__)
settings = get_settings()

# Cache key prefix for task results
TASK_CACHE_PREFIX = "task_result"


def _generate_task_cache_key(
    task_name: str,
    args: tuple,
    kwargs: dict,
    tenant_id: Optional[int] = None,
) -> str:
    """
    Generate a unique cache key for a task invocation.

    Args:
        task_name: Full task name
        args: Positional arguments
        kwargs: Keyword arguments
        tenant_id: Optional tenant ID for scoping

    Returns:
        Cache key string
    """
    # Create a deterministic hash of the arguments
    key_data = {
        "task": task_name,
        "args": [str(a) for a in args],
        "kwargs": {k: str(v) for k, v in sorted(kwargs.items()) if k != "tenant_id"},
    }

    key_string = json.dumps(key_data, sort_keys=True)
    key_hash = hashlib.sha256(key_string.encode()).hexdigest()[:16]

    if tenant_id:
        return f"{TASK_CACHE_PREFIX}:{tenant_id}:{task_name}:{key_hash}"
    return f"{TASK_CACHE_PREFIX}:{task_name}:{key_hash}"


def get_cached_task_result(
    task_name: str,
    args: tuple = (),
    kwargs: dict = None,
    tenant_id: Optional[int] = None,
) -> Tuple[bool, Any]:
    """
    Get cached result for a task.

    Args:
        task_name: Full task name
        args: Positional arguments
        kwargs: Keyword arguments
        tenant_id: Optional tenant ID

    Returns:
        Tuple of (cache_hit: bool, result: Any)
    """
    kwargs = kwargs or {}
    cache_key = _generate_task_cache_key(task_name, args, kwargs, tenant_id)

    try:
        redis_client = redis.from_url(
            settings.celery_broker_url,
            decode_responses=True,
        )

        cached = redis_client.get(cache_key)
        redis_client.close()

        if cached:
            result = json.loads(cached)
            logger.debug(f"Task cache hit for {task_name}")
            return True, result

        return False, None

    except Exception as e:
        logger.warning(f"Task cache get error: {e}")
        return False, None


def set_cached_task_result(
    task_name: str,
    result: Any,
    args: tuple = (),
    kwargs: dict = None,
    tenant_id: Optional[int] = None,
    ttl: Union[int, timedelta] = 3600,
) -> bool:
    """
    Cache a task result.

    Args:
        task_name: Full task name
        result: Task result to cache
        args: Positional arguments
        kwargs: Keyword arguments
        tenant_id: Optional tenant ID
        ttl: Time-to-live in seconds or timedelta

    Returns:
        True if cached successfully
    """
    kwargs = kwargs or {}
    cache_key = _generate_task_cache_key(task_name, args, kwargs, tenant_id)

    if isinstance(ttl, timedelta):
        ttl = int(ttl.total_seconds())

    try:
        redis_client = redis.from_url(
            settings.celery_broker_url,
            decode_responses=True,
        )

        # Serialize result
        serialized = json.dumps(result)
        redis_client.setex(cache_key, ttl, serialized)
        redis_client.close()

        logger.debug(f"Task result cached for {task_name}, TTL: {ttl}s")
        return True

    except Exception as e:
        logger.warning(f"Task cache set error: {e}")
        return False


def invalidate_task_cache(
    task_name: str,
    args: tuple = (),
    kwargs: dict = None,
    tenant_id: Optional[int] = None,
) -> bool:
    """Invalidate a specific task cache entry."""
    kwargs = kwargs or {}
    cache_key = _generate_task_cache_key(task_name, args, kwargs, tenant_id)

    try:
        redis_client = redis.from_url(
            settings.celery_broker_url,
            decode_responses=True,
        )
        redis_client.delete(cache_key)
        redis_client.close()
        return True

    except Exception as e:
        logger.warning(f"Task cache invalidate error: {e}")
        return False


def invalidate_task_cache_pattern(pattern: str) -> int:
    """
    Invalidate all task cache entries matching a pattern.

    Args:
        pattern: Glob pattern (e.g., "task_result:*:sync_items*")

    Returns:
        Number of keys deleted
    """
    try:
        redis_client = redis.from_url(
            settings.celery_broker_url,
            decode_responses=True,
        )

        keys = list(redis_client.scan_iter(match=pattern, count=100))
        if keys:
            deleted = redis_client.delete(*keys)
        else:
            deleted = 0

        redis_client.close()
        return deleted

    except Exception as e:
        logger.warning(f"Task cache pattern invalidate error: {e}")
        return 0


def cached_task(
    ttl: Union[int, timedelta] = 3600,
    key_params: Optional[list] = None,
):
    """
    Decorator to make a Celery task cacheable.

    When applied, the task will check for cached results before executing.
    If a cached result exists and hasn't expired, it returns immediately.

    Args:
        ttl: Cache time-to-live in seconds or timedelta
        key_params: List of kwargs parameter names to include in cache key
                   (defaults to all kwargs)

    Example:
        @logged_task(celery_app, name="app.tasks.sync.fetch_data")
        @cached_task(ttl=timedelta(hours=1))
        async def fetch_data(self, tenant_id: int, resource_id: int):
            # This will only run if not cached
            return await expensive_api_call(resource_id)

    Note:
        - The decorated task should be idempotent
        - Only JSON-serializable results can be cached
        - tenant_id is automatically used for scoping if present
    """
    def decorator(func: Callable):
        import functools

        @functools.wraps(func)
        async def wrapper(self, *args, **kwargs):
            task_name = getattr(self, 'name', func.__name__)
            tenant_id = kwargs.get('tenant_id')

            # Filter kwargs for cache key if specified
            cache_kwargs = kwargs
            if key_params:
                cache_kwargs = {k: v for k, v in kwargs.items() if k in key_params}

            # Check cache
            cache_hit, cached_result = get_cached_task_result(
                task_name, args, cache_kwargs, tenant_id
            )

            if cache_hit:
                logger.info(f"Returning cached result for {task_name}")
                return cached_result

            # Execute task
            import asyncio
            if asyncio.iscoroutinefunction(func):
                result = await func(self, *args, **kwargs)
            else:
                result = func(self, *args, **kwargs)

            # Cache result
            set_cached_task_result(
                task_name, result, args, cache_kwargs, tenant_id, ttl
            )

            return result

        return wrapper
    return decorator


class TaskResultCache:
    """
    Class-based interface for task result caching.

    Useful when you need more control over caching behavior.

    Example:
        cache = TaskResultCache("app.tasks.sync.fetch_data", ttl=3600)

        # Check cache
        if cache.has(tenant_id=1, resource_id=123):
            result = cache.get(tenant_id=1, resource_id=123)
        else:
            result = await fetch_data(tenant_id=1, resource_id=123)
            cache.set(result, tenant_id=1, resource_id=123)
    """

    def __init__(
        self,
        task_name: str,
        ttl: Union[int, timedelta] = 3600,
    ):
        self.task_name = task_name
        self.ttl = ttl

    def get(self, *args, **kwargs) -> Any:
        """Get cached result."""
        tenant_id = kwargs.pop('tenant_id', None)
        hit, result = get_cached_task_result(
            self.task_name, args, kwargs, tenant_id
        )
        return result if hit else None

    def has(self, *args, **kwargs) -> bool:
        """Check if result is cached."""
        tenant_id = kwargs.pop('tenant_id', None)
        hit, _ = get_cached_task_result(
            self.task_name, args, kwargs, tenant_id
        )
        return hit

    def set(self, result: Any, *args, **kwargs) -> bool:
        """Cache a result."""
        tenant_id = kwargs.pop('tenant_id', None)
        return set_cached_task_result(
            self.task_name, result, args, kwargs, tenant_id, self.ttl
        )

    def invalidate(self, *args, **kwargs) -> bool:
        """Invalidate cached result."""
        tenant_id = kwargs.pop('tenant_id', None)
        return invalidate_task_cache(
            self.task_name, args, kwargs, tenant_id
        )

    def invalidate_all(self) -> int:
        """Invalidate all cached results for this task."""
        return invalidate_task_cache_pattern(f"{TASK_CACHE_PREFIX}:*:{self.task_name}:*")
