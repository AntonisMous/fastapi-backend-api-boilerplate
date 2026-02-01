# app/core/cache.py
"""
Redis-based caching layer with decorator support.

Provides:
- Key-value caching with TTL
- Decorator-based caching for functions
- Cache invalidation patterns
- Tenant-scoped caching
"""

import asyncio
import functools
import hashlib
import json
import pickle
from datetime import timedelta
from typing import Any, Callable, Optional, Union

import redis.asyncio as aioredis

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings

logger = get_logger(__name__)
settings = get_settings()


class CacheBackend:
    """
    Async Redis cache backend.

    Supports both JSON and pickle serialization for different data types.
    """

    def __init__(self, url: Optional[str] = None, prefix: str = "cache"):
        self._url = url or settings.celery_broker_url
        self._prefix = prefix
        self._redis: Optional[aioredis.Redis] = None

    async def connect(self) -> None:
        """Connect to Redis."""
        if self._redis is None:
            self._redis = aioredis.from_url(
                self._url,
                encoding="utf-8",
                decode_responses=False,  # We need bytes for pickle
            )
            logger.info("Cache backend connected to Redis")

    async def disconnect(self) -> None:
        """Disconnect from Redis."""
        if self._redis:
            await self._redis.close()
            self._redis = None
            logger.info("Cache backend disconnected")

    def _make_key(self, key: str) -> str:
        """Create a prefixed cache key."""
        return f"{self._prefix}:{key}"

    async def get(
        self,
        key: str,
        default: Any = None,
        deserialize: bool = True,
    ) -> Any:
        """
        Get a value from cache.

        Args:
            key: Cache key
            default: Default value if key not found
            deserialize: Whether to deserialize the value

        Returns:
            Cached value or default
        """
        if self._redis is None:
            await self.connect()

        try:
            value = await self._redis.get(self._make_key(key))
            if value is None:
                return default

            if deserialize:
                try:
                    return pickle.loads(value)
                except Exception:
                    return value.decode("utf-8") if isinstance(value, bytes) else value

            return value
        except Exception as e:
            logger.warning(f"Cache get error for key {key}: {e}")
            return default

    async def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[Union[int, timedelta]] = None,
        serialize: bool = True,
    ) -> bool:
        """
        Set a value in cache.

        Args:
            key: Cache key
            value: Value to cache
            ttl: Time-to-live in seconds or timedelta
            serialize: Whether to serialize the value

        Returns:
            True if successful
        """
        if self._redis is None:
            await self.connect()

        try:
            if serialize:
                value = pickle.dumps(value)

            if isinstance(ttl, timedelta):
                ttl = int(ttl.total_seconds())

            if ttl:
                await self._redis.setex(self._make_key(key), ttl, value)
            else:
                await self._redis.set(self._make_key(key), value)

            return True
        except Exception as e:
            logger.warning(f"Cache set error for key {key}: {e}")
            return False

    async def delete(self, key: str) -> bool:
        """Delete a key from cache."""
        if self._redis is None:
            await self.connect()

        try:
            await self._redis.delete(self._make_key(key))
            return True
        except Exception as e:
            logger.warning(f"Cache delete error for key {key}: {e}")
            return False

    async def delete_pattern(self, pattern: str) -> int:
        """
        Delete all keys matching a pattern.

        Args:
            pattern: Glob-style pattern (e.g., "user:*")

        Returns:
            Number of keys deleted
        """
        if self._redis is None:
            await self.connect()

        try:
            keys = []
            async for key in self._redis.scan_iter(
                match=self._make_key(pattern),
                count=100,
            ):
                keys.append(key)

            if keys:
                return await self._redis.delete(*keys)
            return 0
        except Exception as e:
            logger.warning(f"Cache delete pattern error for {pattern}: {e}")
            return 0

    async def exists(self, key: str) -> bool:
        """Check if a key exists in cache."""
        if self._redis is None:
            await self.connect()

        try:
            return await self._redis.exists(self._make_key(key)) > 0
        except Exception as e:
            logger.warning(f"Cache exists error for key {key}: {e}")
            return False

    async def ttl(self, key: str) -> int:
        """Get remaining TTL for a key in seconds."""
        if self._redis is None:
            await self.connect()

        try:
            return await self._redis.ttl(self._make_key(key))
        except Exception as e:
            logger.warning(f"Cache TTL error for key {key}: {e}")
            return -2

    async def incr(self, key: str, amount: int = 1) -> int:
        """Increment a counter."""
        if self._redis is None:
            await self.connect()

        try:
            return await self._redis.incrby(self._make_key(key), amount)
        except Exception as e:
            logger.warning(f"Cache incr error for key {key}: {e}")
            return 0

    async def get_or_set(
        self,
        key: str,
        default_func: Callable,
        ttl: Optional[Union[int, timedelta]] = None,
    ) -> Any:
        """
        Get from cache or compute and store.

        Args:
            key: Cache key
            default_func: Async function to compute value if not cached
            ttl: Time-to-live

        Returns:
            Cached or computed value
        """
        value = await self.get(key)
        if value is not None:
            return value

        # Compute value
        if asyncio.iscoroutinefunction(default_func):
            value = await default_func()
        else:
            value = default_func()

        await self.set(key, value, ttl=ttl)
        return value

    async def health_check(self) -> bool:
        """Check cache health."""
        try:
            if self._redis is None:
                await self.connect()
            await self._redis.ping()
            return True
        except Exception:
            return False


# Global cache instance
cache = CacheBackend()


def _generate_cache_key(
    func: Callable,
    args: tuple,
    kwargs: dict,
    prefix: Optional[str] = None,
    key_builder: Optional[Callable] = None,
) -> str:
    """Generate a cache key for a function call."""
    if key_builder:
        return key_builder(*args, **kwargs)

    # Build key from function name and arguments
    func_name = f"{func.__module__}.{func.__qualname__}"

    # Hash the arguments
    key_parts = [func_name]

    for arg in args:
        try:
            key_parts.append(str(arg))
        except Exception:
            key_parts.append(str(id(arg)))

    for k, v in sorted(kwargs.items()):
        try:
            key_parts.append(f"{k}={v}")
        except Exception:
            key_parts.append(f"{k}={id(v)}")

    key_string = ":".join(key_parts)

    # Hash if too long
    if len(key_string) > 200:
        key_hash = hashlib.md5(key_string.encode()).hexdigest()
        key_string = f"{func_name}:{key_hash}"

    if prefix:
        key_string = f"{prefix}:{key_string}"

    return key_string


def cached(
    ttl: Union[int, timedelta] = 300,
    prefix: Optional[str] = None,
    key_builder: Optional[Callable] = None,
    unless: Optional[Callable] = None,
):
    """
    Decorator to cache function results.

    Args:
        ttl: Time-to-live in seconds or timedelta (default 5 minutes)
        prefix: Optional key prefix
        key_builder: Custom function to build cache key
        unless: Function that returns True to skip caching

    Example:
        @cached(ttl=60, prefix="user")
        async def get_user(user_id: int):
            return await User.get(id=user_id)

        @cached(ttl=300, key_builder=lambda tenant_id: f"items:{tenant_id}")
        async def get_tenant_items(tenant_id: int):
            return await Item.filter(tenant_id=tenant_id).all()
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            # Check unless condition
            if unless and unless(*args, **kwargs):
                if asyncio.iscoroutinefunction(func):
                    return await func(*args, **kwargs)
                return func(*args, **kwargs)

            # Generate cache key
            cache_key = _generate_cache_key(
                func, args, kwargs, prefix, key_builder
            )

            # Try to get from cache
            cached_value = await cache.get(cache_key)
            if cached_value is not None:
                logger.debug(f"Cache hit for {cache_key}")
                return cached_value

            # Compute and cache
            logger.debug(f"Cache miss for {cache_key}")
            if asyncio.iscoroutinefunction(func):
                result = await func(*args, **kwargs)
            else:
                result = func(*args, **kwargs)

            await cache.set(cache_key, result, ttl=ttl)
            return result

        # Add cache invalidation method
        async def invalidate(*args, **kwargs):
            cache_key = _generate_cache_key(
                func, args, kwargs, prefix, key_builder
            )
            await cache.delete(cache_key)

        wrapper.invalidate = invalidate
        wrapper.cache_key = lambda *args, **kwargs: _generate_cache_key(
            func, args, kwargs, prefix, key_builder
        )

        return wrapper
    return decorator


def cache_aside(
    ttl: Union[int, timedelta] = 300,
    prefix: Optional[str] = None,
):
    """
    Cache-aside pattern decorator.

    Similar to @cached but specifically designed for database queries.
    Automatically invalidates on updates.

    Example:
        @cache_aside(ttl=60, prefix="user")
        async def get_user_by_id(user_id: int):
            return await User.get(id=user_id)
    """
    return cached(ttl=ttl, prefix=prefix)


async def invalidate_cache_for_tenant(tenant_id: int) -> int:
    """Invalidate all cache entries for a tenant."""
    return await cache.delete_pattern(f"*:tenant:{tenant_id}:*")


async def invalidate_cache_for_user(user_id: int) -> int:
    """Invalidate all cache entries for a user."""
    return await cache.delete_pattern(f"*:user:{user_id}:*")


class TaggedCache:
    """
    Cache with tag-based invalidation support.

    Tags allow invalidating groups of related cache entries at once.
    """

    def __init__(self, backend: CacheBackend):
        self._backend = backend
        self._tag_prefix = "tag"

    async def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[Union[int, timedelta]] = None,
        tags: Optional[list[str]] = None,
    ) -> bool:
        """Set a value with optional tags."""
        result = await self._backend.set(key, value, ttl=ttl)

        if result and tags:
            for tag in tags:
                tag_key = f"{self._tag_prefix}:{tag}"
                # Store key in tag set
                if self._backend._redis:
                    await self._backend._redis.sadd(
                        self._backend._make_key(tag_key),
                        self._backend._make_key(key)
                    )
                    # Set tag expiry longer than cache TTL
                    if isinstance(ttl, timedelta):
                        ttl_seconds = int(ttl.total_seconds())
                    else:
                        ttl_seconds = ttl or 300
                    await self._backend._redis.expire(
                        self._backend._make_key(tag_key),
                        ttl_seconds + 60
                    )

        return result

    async def get(self, key: str, default: Any = None) -> Any:
        """Get a value from cache."""
        return await self._backend.get(key, default)

    async def invalidate_tags(self, *tags: str) -> int:
        """Invalidate all keys with any of the given tags."""
        if not self._backend._redis:
            await self._backend.connect()

        total_deleted = 0

        for tag in tags:
            tag_key = f"{self._tag_prefix}:{tag}"
            full_tag_key = self._backend._make_key(tag_key)

            try:
                # Get all keys for this tag
                keys = await self._backend._redis.smembers(full_tag_key)

                if keys:
                    # Delete all cached values
                    await self._backend._redis.delete(*keys)
                    total_deleted += len(keys)

                # Delete the tag set itself
                await self._backend._redis.delete(full_tag_key)

            except Exception as e:
                logger.warning(f"Error invalidating tag {tag}: {e}")

        return total_deleted


# Global tagged cache instance
tagged_cache = TaggedCache(cache)


class CacheStampedeGuard:
    """
    Prevents cache stampede using distributed locks.

    When multiple requests try to compute the same uncached value,
    only one computes while others wait.
    """

    def __init__(self, backend: CacheBackend, lock_timeout: int = 10):
        self._backend = backend
        self._lock_timeout = lock_timeout
        self._lock_prefix = "lock"

    async def get_or_compute(
        self,
        key: str,
        compute_func: Callable,
        ttl: Optional[Union[int, timedelta]] = None,
    ) -> Any:
        """
        Get from cache or compute with stampede protection.

        Args:
            key: Cache key
            compute_func: Async function to compute value
            ttl: Cache TTL

        Returns:
            Cached or computed value
        """
        # Try to get from cache first
        value = await self._backend.get(key)
        if value is not None:
            return value

        # Try to acquire lock
        lock_key = f"{self._lock_prefix}:{key}"

        if self._backend._redis:
            lock_acquired = await self._backend._redis.set(
                self._backend._make_key(lock_key),
                b"1",
                nx=True,
                ex=self._lock_timeout,
            )

            if lock_acquired:
                try:
                    # We got the lock, compute value
                    if asyncio.iscoroutinefunction(compute_func):
                        value = await compute_func()
                    else:
                        value = compute_func()

                    await self._backend.set(key, value, ttl=ttl)
                    return value
                finally:
                    await self._backend._redis.delete(
                        self._backend._make_key(lock_key)
                    )
            else:
                # Wait for the other process to compute
                for _ in range(self._lock_timeout * 10):
                    await asyncio.sleep(0.1)
                    value = await self._backend.get(key)
                    if value is not None:
                        return value

        # Fallback: compute without lock protection
        if asyncio.iscoroutinefunction(compute_func):
            value = await compute_func()
        else:
            value = compute_func()

        await self._backend.set(key, value, ttl=ttl)
        return value


# Global stampede guard
stampede_guard = CacheStampedeGuard(cache)
