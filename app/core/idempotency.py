# app/core/idempotency.py
"""
Idempotency key support for API operations.

Ensures that operations with the same idempotency key return the same result
without executing the operation multiple times. This is crucial for:
- Payment processing
- Order creation
- Any operation that must not be duplicated

Usage:
    1. Client sends X-Idempotency-Key header with a unique value (e.g., UUID)
    2. Server checks if this key has been used before
    3. If yes, return the cached response
    4. If no, process the request and cache the response
"""

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

from app.core.custom_logger import get_logger

logger = get_logger(__name__)

# Default TTL for idempotency keys (24 hours)
DEFAULT_TTL_HOURS = 24


class IdempotencyKeyStore:
    """
    Abstract interface for idempotency key storage.

    Can be implemented with Redis, database, or in-memory storage.
    """

    async def get(self, key: str) -> Optional[Dict[str, Any]]:
        """Get stored response for an idempotency key."""
        raise NotImplementedError

    async def set(
        self,
        key: str,
        response: Dict[str, Any],
        ttl_seconds: int = DEFAULT_TTL_HOURS * 3600,
    ) -> None:
        """Store response for an idempotency key."""
        raise NotImplementedError

    async def lock(self, key: str, timeout: int = 30) -> bool:
        """Acquire a lock for processing a request."""
        raise NotImplementedError

    async def unlock(self, key: str) -> None:
        """Release a lock."""
        raise NotImplementedError

    async def delete(self, key: str) -> None:
        """Delete an idempotency key."""
        raise NotImplementedError


class RedisIdempotencyStore(IdempotencyKeyStore):
    """Redis-based idempotency key storage."""

    def __init__(self, redis_url: Optional[str] = None, prefix: str = "idempotency"):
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

    def _make_key(self, key: str) -> str:
        """Create prefixed key."""
        return f"{self.prefix}:{key}"

    def _make_lock_key(self, key: str) -> str:
        """Create lock key."""
        return f"{self.prefix}:lock:{key}"

    async def get(self, key: str) -> Optional[Dict[str, Any]]:
        """Get stored response for an idempotency key."""
        redis = await self._get_redis()
        data = await redis.get(self._make_key(key))

        if data:
            try:
                return json.loads(data)
            except json.JSONDecodeError:
                logger.error(f"Invalid JSON in idempotency store for key: {key}")
                return None

        return None

    async def set(
        self,
        key: str,
        response: Dict[str, Any],
        ttl_seconds: int = DEFAULT_TTL_HOURS * 3600,
    ) -> None:
        """Store response for an idempotency key."""
        redis = await self._get_redis()
        data = json.dumps(response)
        await redis.setex(self._make_key(key), ttl_seconds, data)

    async def lock(self, key: str, timeout: int = 30) -> bool:
        """Acquire a lock for processing a request."""
        redis = await self._get_redis()
        lock_key = self._make_lock_key(key)

        # Use SET NX (only set if not exists) with expiration
        result = await redis.set(lock_key, "locked", nx=True, ex=timeout)
        return result is not None

    async def unlock(self, key: str) -> None:
        """Release a lock."""
        redis = await self._get_redis()
        await redis.delete(self._make_lock_key(key))

    async def delete(self, key: str) -> None:
        """Delete an idempotency key."""
        redis = await self._get_redis()
        await redis.delete(self._make_key(key))


class InMemoryIdempotencyStore(IdempotencyKeyStore):
    """In-memory idempotency store for testing/development."""

    def __init__(self):
        self._store: Dict[str, Tuple[Dict[str, Any], datetime]] = {}
        self._locks: Dict[str, datetime] = {}

    async def get(self, key: str) -> Optional[Dict[str, Any]]:
        """Get stored response."""
        if key in self._store:
            data, expires_at = self._store[key]
            if datetime.utcnow() < expires_at:
                return data
            else:
                del self._store[key]
        return None

    async def set(
        self,
        key: str,
        response: Dict[str, Any],
        ttl_seconds: int = DEFAULT_TTL_HOURS * 3600,
    ) -> None:
        """Store response."""
        expires_at = datetime.utcnow() + timedelta(seconds=ttl_seconds)
        self._store[key] = (response, expires_at)

    async def lock(self, key: str, timeout: int = 30) -> bool:
        """Acquire a lock."""
        now = datetime.utcnow()

        # Check if lock exists and is still valid
        if key in self._locks:
            if self._locks[key] > now:
                return False
            del self._locks[key]

        # Set lock
        self._locks[key] = now + timedelta(seconds=timeout)
        return True

    async def unlock(self, key: str) -> None:
        """Release a lock."""
        if key in self._locks:
            del self._locks[key]

    async def delete(self, key: str) -> None:
        """Delete a key."""
        if key in self._store:
            del self._store[key]


# Global store instance
_store: Optional[IdempotencyKeyStore] = None


def get_idempotency_store() -> IdempotencyKeyStore:
    """Get or create the idempotency store."""
    global _store

    if _store is None:
        from app.core.settings_factory import get_settings

        settings = get_settings()

        if settings.testing:
            _store = InMemoryIdempotencyStore()
        else:
            _store = RedisIdempotencyStore()

    return _store


def generate_idempotency_key(
    method: str,
    path: str,
    body: Optional[bytes] = None,
    user_id: Optional[int] = None,
) -> str:
    """
    Generate an idempotency key from request data.

    This is useful when the client doesn't provide an idempotency key
    and you want to derive one from the request content.

    Args:
        method: HTTP method
        path: Request path
        body: Request body
        user_id: User ID (for user-scoped idempotency)

    Returns:
        SHA-256 hash of the request data
    """
    data = f"{method}:{path}"

    if user_id:
        data += f":{user_id}"

    if body:
        data += f":{body.decode('utf-8', errors='ignore')}"

    return hashlib.sha256(data.encode()).hexdigest()


async def check_idempotency(
    idempotency_key: str,
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """
    Check if a request with this idempotency key has been processed.

    Args:
        idempotency_key: The idempotency key

    Returns:
        Tuple of (is_duplicate, cached_response)
    """
    store = get_idempotency_store()
    cached = await store.get(idempotency_key)

    if cached:
        return True, cached

    return False, None


async def save_idempotent_response(
    idempotency_key: str,
    status_code: int,
    body: Any,
    headers: Optional[Dict[str, str]] = None,
    ttl_hours: int = DEFAULT_TTL_HOURS,
) -> None:
    """
    Save a response for an idempotency key.

    Args:
        idempotency_key: The idempotency key
        status_code: HTTP status code
        body: Response body (will be JSON serialized)
        headers: Response headers to cache
        ttl_hours: Time to live in hours
    """
    store = get_idempotency_store()

    response_data = {
        "status_code": status_code,
        "body": body,
        "headers": headers or {},
        "cached_at": datetime.utcnow().isoformat(),
    }

    await store.set(
        idempotency_key,
        response_data,
        ttl_seconds=ttl_hours * 3600,
    )


async def acquire_idempotency_lock(
    idempotency_key: str,
    timeout: int = 30,
) -> bool:
    """
    Acquire a lock for processing a request.

    This prevents race conditions when multiple identical requests arrive
    at the same time.

    Args:
        idempotency_key: The idempotency key
        timeout: Lock timeout in seconds

    Returns:
        True if lock acquired, False otherwise
    """
    store = get_idempotency_store()
    return await store.lock(idempotency_key, timeout)


async def release_idempotency_lock(idempotency_key: str) -> None:
    """Release an idempotency lock."""
    store = get_idempotency_store()
    await store.unlock(idempotency_key)
