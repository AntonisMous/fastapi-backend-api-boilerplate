# app/features/feature_flags/service.py
"""
Feature flags service with caching and evaluation logic.
"""

import functools
from typing import Callable, Dict, List, Optional

from app.core.custom_logger import get_logger
from app.features.feature_flags.model import FeatureFlag, FeatureFlagType

logger = get_logger(__name__)

# In-memory cache for feature flags
_flag_cache: Dict[str, FeatureFlag] = {}
_cache_loaded = False


async def load_flags() -> None:
    """Load all feature flags into memory cache."""
    global _flag_cache, _cache_loaded

    flags = await FeatureFlag.all()
    _flag_cache = {f.key: f for f in flags}
    _cache_loaded = True
    logger.info(f"Loaded {len(_flag_cache)} feature flags into cache")


async def refresh_flag(key: str) -> Optional[FeatureFlag]:
    """Refresh a single flag in the cache."""
    flag = await FeatureFlag.get_or_none(key=key)
    if flag:
        _flag_cache[key] = flag
    elif key in _flag_cache:
        del _flag_cache[key]
    return flag


async def get_flag(key: str) -> Optional[FeatureFlag]:
    """Get a feature flag by key."""
    global _cache_loaded

    if not _cache_loaded:
        await load_flags()

    if key in _flag_cache:
        return _flag_cache[key]

    # Try loading from database
    flag = await FeatureFlag.get_or_none(key=key)
    if flag:
        _flag_cache[key] = flag
    return flag


async def is_enabled(
    key: str,
    user_id: Optional[int] = None,
    tenant_id: Optional[int] = None,
    default: bool = False,
) -> bool:
    """
    Check if a feature flag is enabled.

    Args:
        key: Feature flag key
        user_id: Optional user ID for user-specific checks
        tenant_id: Optional tenant ID for tenant-specific checks
        default: Default value if flag doesn't exist

    Returns:
        True if the feature is enabled
    """
    flag = await get_flag(key)

    if not flag:
        return default

    if user_id:
        return flag.is_enabled_for_user(user_id, tenant_id)
    elif tenant_id:
        return flag.is_enabled_for_tenant(tenant_id)
    else:
        return flag.is_enabled


async def create_flag(
    key: str,
    name: str,
    description: Optional[str] = None,
    flag_type: FeatureFlagType = FeatureFlagType.BOOLEAN,
    is_enabled: bool = False,
    percentage: int = 0,
    created_by_email: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> FeatureFlag:
    """Create a new feature flag."""
    flag = await FeatureFlag.create(
        key=key,
        name=name,
        description=description,
        flag_type=flag_type,
        is_enabled=is_enabled,
        percentage=percentage,
        created_by_email=created_by_email,
        metadata=metadata,
    )
    _flag_cache[key] = flag
    return flag


async def update_flag(
    key: str,
    **updates,
) -> Optional[FeatureFlag]:
    """Update a feature flag."""
    flag = await FeatureFlag.get_or_none(key=key)
    if not flag:
        return None

    for field, value in updates.items():
        if hasattr(flag, field):
            setattr(flag, field, value)

    await flag.save()
    _flag_cache[key] = flag
    return flag


async def delete_flag(key: str) -> bool:
    """Delete a feature flag."""
    flag = await FeatureFlag.get_or_none(key=key)
    if not flag:
        return False

    await flag.delete()
    if key in _flag_cache:
        del _flag_cache[key]
    return True


async def enable_for_tenant(key: str, tenant_id: int) -> Optional[FeatureFlag]:
    """Enable a flag for a specific tenant."""
    flag = await FeatureFlag.get_or_none(key=key)
    if not flag:
        return None

    if tenant_id not in flag.enabled_tenants:
        flag.enabled_tenants.append(tenant_id)
    if tenant_id in flag.disabled_tenants:
        flag.disabled_tenants.remove(tenant_id)

    await flag.save()
    _flag_cache[key] = flag
    return flag


async def disable_for_tenant(key: str, tenant_id: int) -> Optional[FeatureFlag]:
    """Disable a flag for a specific tenant."""
    flag = await FeatureFlag.get_or_none(key=key)
    if not flag:
        return None

    if tenant_id not in flag.disabled_tenants:
        flag.disabled_tenants.append(tenant_id)
    if tenant_id in flag.enabled_tenants:
        flag.enabled_tenants.remove(tenant_id)

    await flag.save()
    _flag_cache[key] = flag
    return flag


async def enable_for_user(key: str, user_id: int) -> Optional[FeatureFlag]:
    """Enable a flag for a specific user."""
    flag = await FeatureFlag.get_or_none(key=key)
    if not flag:
        return None

    if user_id not in flag.enabled_users:
        flag.enabled_users.append(user_id)
    if user_id in flag.disabled_users:
        flag.disabled_users.remove(user_id)

    await flag.save()
    _flag_cache[key] = flag
    return flag


async def list_all_flags() -> List[FeatureFlag]:
    """List all feature flags."""
    return await FeatureFlag.all().order_by("key")


async def get_flags_for_tenant(tenant_id: int) -> Dict[str, bool]:
    """Get all flag states for a tenant."""
    if not _cache_loaded:
        await load_flags()

    return {
        key: flag.is_enabled_for_tenant(tenant_id)
        for key, flag in _flag_cache.items()
    }


async def get_flags_for_user(user_id: int, tenant_id: Optional[int] = None) -> Dict[str, bool]:
    """Get all flag states for a user."""
    if not _cache_loaded:
        await load_flags()

    return {
        key: flag.is_enabled_for_user(user_id, tenant_id)
        for key, flag in _flag_cache.items()
    }


def feature_flag(
    key: str,
    default: bool = False,
    fallback: Optional[Callable] = None,
):
    """
    Decorator to conditionally execute a function based on a feature flag.

    If the flag is disabled, either returns None or calls the fallback function.

    Args:
        key: Feature flag key
        default: Default if flag doesn't exist
        fallback: Optional fallback function to call if disabled

    Example:
        @feature_flag("new_checkout_flow")
        async def new_checkout(user_id: int):
            return await process_new_checkout(user_id)

        @feature_flag("experimental_feature", fallback=legacy_implementation)
        async def experimental_feature():
            return await new_implementation()
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            # Try to extract user_id and tenant_id from kwargs
            user_id = kwargs.get("user_id") or kwargs.get("user", {}).get("id")
            tenant_id = kwargs.get("tenant_id") or kwargs.get("tenant", {}).get("id")

            enabled = await is_enabled(key, user_id, tenant_id, default)

            if enabled:
                return await func(*args, **kwargs)
            elif fallback:
                return await fallback(*args, **kwargs) if callable(fallback) else fallback
            else:
                return None

        return wrapper
    return decorator


def require_feature(key: str, error_message: Optional[str] = None):
    """
    Decorator that raises an error if the feature flag is disabled.

    Example:
        @require_feature("beta_feature", "This feature is not available yet")
        async def beta_endpoint():
            return {"message": "Welcome to beta!"}
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            user_id = kwargs.get("user_id")
            tenant_id = kwargs.get("tenant_id")

            enabled = await is_enabled(key, user_id, tenant_id)

            if not enabled:
                from app.core.exceptions import ApplicationException
                raise ApplicationException(
                    status_code=403,
                    detail=error_message or f"Feature '{key}' is not enabled",
                )

            return await func(*args, **kwargs)

        return wrapper
    return decorator
