# app/core/sentry.py
"""
Sentry integration for error tracking and performance monitoring.

Provides:
- Automatic exception capture
- Performance transaction tracing
- Context enrichment (user, tenant, request)
- Custom tags and breadcrumbs
- Release tracking
"""

import functools
from contextlib import contextmanager
from typing import Any, Callable, Dict, Optional

from app.core.custom_logger import get_logger

logger = get_logger(__name__)

# Global flag to track initialization
_initialized = False


def init_sentry() -> bool:
    """
    Initialize Sentry SDK.

    Returns True if initialized successfully, False otherwise.
    """
    global _initialized

    if _initialized:
        return True

    try:
        from app.core.settings_factory import get_settings
        settings = get_settings()

        # Check if Sentry is configured
        sentry_dsn = getattr(settings, "sentry_dsn", None)
        if not sentry_dsn:
            logger.info("Sentry DSN not configured, skipping initialization")
            return False

        import sentry_sdk
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.starlette import StarletteIntegration
        from sentry_sdk.integrations.celery import CeleryIntegration
        from sentry_sdk.integrations.redis import RedisIntegration
        from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
        from sentry_sdk.integrations.logging import LoggingIntegration

        # Configure integrations
        integrations = [
            FastApiIntegration(transaction_style="endpoint"),
            StarletteIntegration(transaction_style="endpoint"),
            CeleryIntegration(),
            RedisIntegration(),
            LoggingIntegration(
                level=None,  # Capture all levels as breadcrumbs
                event_level=40,  # Only send ERROR and above as events
            ),
        ]

        # Get sample rate from settings
        traces_sample_rate = getattr(settings, "sentry_traces_sample_rate", 0.1)
        profiles_sample_rate = getattr(settings, "sentry_profiles_sample_rate", 0.1)

        sentry_sdk.init(
            dsn=sentry_dsn,
            environment=settings.environment,
            release=f"{settings.app_name}@{settings.app_version}",
            integrations=integrations,
            traces_sample_rate=traces_sample_rate,
            profiles_sample_rate=profiles_sample_rate,
            send_default_pii=False,  # Don't send PII by default
            attach_stacktrace=True,
            before_send=_before_send,
            before_send_transaction=_before_send_transaction,
        )

        _initialized = True
        logger.info(
            f"Sentry initialized",
            extra={
                "environment": settings.environment,
                "release": f"{settings.app_name}@{settings.app_version}",
                "traces_sample_rate": traces_sample_rate,
            },
        )

        return True

    except ImportError:
        logger.warning(
            "sentry-sdk not installed. Install with: pip install sentry-sdk[fastapi]"
        )
        return False

    except Exception as e:
        logger.error(f"Failed to initialize Sentry: {e}")
        return False


def _before_send(event: Dict, hint: Dict) -> Optional[Dict]:
    """
    Process event before sending to Sentry.

    Use this to:
    - Filter out certain exceptions
    - Scrub sensitive data
    - Add additional context
    """
    # Filter out health check errors
    if "exception" in event:
        for exc_info in event.get("exception", {}).get("values", []):
            exc_type = exc_info.get("type", "")
            if exc_type in ("HealthCheckError", "CancelledError"):
                return None

    # Scrub sensitive data from request
    if "request" in event:
        request_data = event["request"]

        # Remove sensitive headers
        if "headers" in request_data:
            sensitive_headers = {"authorization", "cookie", "x-api-key"}
            request_data["headers"] = {
                k: "[REDACTED]" if k.lower() in sensitive_headers else v
                for k, v in request_data.get("headers", {}).items()
            }

        # Remove sensitive body fields
        if "data" in request_data and isinstance(request_data["data"], dict):
            request_data["data"] = _scrub_dict(request_data["data"])

    return event


def _before_send_transaction(event: Dict, hint: Dict) -> Optional[Dict]:
    """
    Process transaction before sending to Sentry.

    Filter out health check transactions.
    """
    transaction_name = event.get("transaction", "")

    # Skip health check endpoints
    if any(path in transaction_name for path in ["/health", "/livez", "/readyz", "/metrics"]):
        return None

    return event


def _scrub_dict(data: Dict, sensitive_fields: set = None) -> Dict:
    """Recursively scrub sensitive fields from a dictionary."""
    if sensitive_fields is None:
        sensitive_fields = {
            "password", "token", "secret", "api_key", "apikey",
            "access_token", "refresh_token", "credit_card", "ssn",
        }

    scrubbed = {}
    for key, value in data.items():
        if key.lower() in sensitive_fields:
            scrubbed[key] = "[REDACTED]"
        elif isinstance(value, dict):
            scrubbed[key] = _scrub_dict(value, sensitive_fields)
        else:
            scrubbed[key] = value

    return scrubbed


def set_user_context(
    user_id: Optional[int] = None,
    email: Optional[str] = None,
    username: Optional[str] = None,
    ip_address: Optional[str] = None,
) -> None:
    """
    Set user context for Sentry events.

    Call this after user authentication.
    """
    if not _initialized:
        return

    try:
        import sentry_sdk

        user_data = {}
        if user_id:
            user_data["id"] = str(user_id)
        if email:
            user_data["email"] = email
        if username:
            user_data["username"] = username
        if ip_address:
            user_data["ip_address"] = ip_address

        if user_data:
            sentry_sdk.set_user(user_data)

    except Exception as e:
        logger.debug(f"Failed to set Sentry user context: {e}")


def set_tenant_context(
    tenant_id: Optional[int] = None,
    tenant_name: Optional[str] = None,
) -> None:
    """Set tenant context as Sentry tags."""
    if not _initialized:
        return

    try:
        import sentry_sdk

        if tenant_id:
            sentry_sdk.set_tag("tenant.id", str(tenant_id))
        if tenant_name:
            sentry_sdk.set_tag("tenant.name", tenant_name)

    except Exception as e:
        logger.debug(f"Failed to set Sentry tenant context: {e}")


def add_breadcrumb(
    message: str,
    category: str = "custom",
    level: str = "info",
    data: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Add a breadcrumb to the current Sentry scope.

    Breadcrumbs are shown in the event trail.
    """
    if not _initialized:
        return

    try:
        import sentry_sdk

        sentry_sdk.add_breadcrumb(
            message=message,
            category=category,
            level=level,
            data=data,
        )

    except Exception as e:
        logger.debug(f"Failed to add Sentry breadcrumb: {e}")


def capture_exception(
    exception: Exception,
    extra: Optional[Dict[str, Any]] = None,
    tags: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """
    Capture an exception and send to Sentry.

    Returns the event ID if captured, None otherwise.
    """
    if not _initialized:
        return None

    try:
        import sentry_sdk

        with sentry_sdk.push_scope() as scope:
            if extra:
                for key, value in extra.items():
                    scope.set_extra(key, value)

            if tags:
                for key, value in tags.items():
                    scope.set_tag(key, value)

            return sentry_sdk.capture_exception(exception)

    except Exception as e:
        logger.error(f"Failed to capture exception in Sentry: {e}")
        return None


def capture_message(
    message: str,
    level: str = "info",
    extra: Optional[Dict[str, Any]] = None,
    tags: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """
    Capture a message and send to Sentry.

    Returns the event ID if captured, None otherwise.
    """
    if not _initialized:
        return None

    try:
        import sentry_sdk

        with sentry_sdk.push_scope() as scope:
            if extra:
                for key, value in extra.items():
                    scope.set_extra(key, value)

            if tags:
                for key, value in tags.items():
                    scope.set_tag(key, value)

            return sentry_sdk.capture_message(message, level=level)

    except Exception as e:
        logger.error(f"Failed to capture message in Sentry: {e}")
        return None


@contextmanager
def sentry_span(
    op: str,
    description: str,
    tags: Optional[Dict[str, str]] = None,
):
    """
    Context manager to create a Sentry span for performance monitoring.

    Example:
        with sentry_span("db.query", "Fetch user by ID"):
            user = await get_user(user_id)
    """
    if not _initialized:
        yield
        return

    try:
        import sentry_sdk

        with sentry_sdk.start_span(op=op, description=description) as span:
            if tags:
                for key, value in tags.items():
                    span.set_tag(key, value)
            yield span

    except Exception:
        yield


def traced(
    op: Optional[str] = None,
    description: Optional[str] = None,
):
    """
    Decorator to trace a function with Sentry performance monitoring.

    Example:
        @traced(op="service.process", description="Process order")
        async def process_order(order_id: int):
            ...
    """
    def decorator(func: Callable) -> Callable:
        span_op = op or f"function.{func.__name__}"
        span_desc = description or func.__name__

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            with sentry_span(span_op, span_desc):
                return await func(*args, **kwargs)

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            with sentry_span(span_op, span_desc):
                return func(*args, **kwargs)

        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator


def flush(timeout: float = 2.0) -> None:
    """
    Flush pending Sentry events.

    Call this before application shutdown.
    """
    if not _initialized:
        return

    try:
        import sentry_sdk
        sentry_sdk.flush(timeout=timeout)
        logger.info("Sentry events flushed")
    except Exception as e:
        logger.error(f"Failed to flush Sentry events: {e}")
