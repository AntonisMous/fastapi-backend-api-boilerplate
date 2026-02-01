# app/features/audit/service.py
"""
Audit logging service with helper functions and decorators.
"""

import functools
from typing import Any, Callable, Dict, Optional

from app.core.context import get_correlation_id
from app.core.custom_logger import get_logger
from app.features.audit.model import AuditAction
from app.features.audit.repository import AuditLogRepository
from app.features.tenants.model import Tenant
from app.features.users.model import User

logger = get_logger(__name__)

# Fields to mask in audit logs
SENSITIVE_FIELDS = {
    "password",
    "password_hash",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "secret_key",
    "credit_card",
    "card_number",
    "cvv",
    "ssn",
}


def sanitize_data(data: Any, depth: int = 0, max_depth: int = 5) -> Any:
    """
    Sanitize sensitive data for audit logging.

    Recursively masks sensitive fields in dictionaries.
    """
    if depth > max_depth:
        return "..."

    if data is None:
        return None

    if isinstance(data, dict):
        sanitized = {}
        for key, value in data.items():
            if key.lower() in SENSITIVE_FIELDS:
                sanitized[key] = "***REDACTED***"
            else:
                sanitized[key] = sanitize_data(value, depth + 1, max_depth)
        return sanitized

    if isinstance(data, list):
        return [sanitize_data(item, depth + 1, max_depth) for item in data[:100]]

    if isinstance(data, str) and len(data) > 1000:
        return data[:1000] + "...(truncated)"

    return data


async def log_action(
    action: AuditAction,
    resource_type: str,
    resource_id: Optional[str] = None,
    user: Optional[User] = None,
    tenant: Optional[Tenant] = None,
    description: Optional[str] = None,
    request_method: Optional[str] = None,
    request_path: Optional[str] = None,
    request_body: Optional[Dict[str, Any]] = None,
    response_status: Optional[int] = None,
    changes: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Log an audit event.

    This is the main function to use for audit logging throughout the application.

    Args:
        action: Type of action being logged
        resource_type: Type of resource (e.g., "user", "item", "task")
        resource_id: ID of the resource
        user: User performing the action
        tenant: Tenant context
        description: Human-readable description
        request_method: HTTP method
        request_path: Request path
        request_body: Sanitized request body
        response_status: HTTP response status
        changes: Before/after changes for updates
        ip_address: Client IP address
        user_agent: Client user agent
        metadata: Additional metadata

    Example:
        await log_action(
            action=AuditAction.CREATE,
            resource_type="item",
            resource_id=str(item.id),
            user=current_user,
            tenant=current_tenant,
            description=f"Created item: {item.name}",
        )
    """
    try:
        # Sanitize request body
        if request_body:
            request_body = sanitize_data(request_body)

        # Sanitize changes
        if changes:
            changes = sanitize_data(changes)

        await AuditLogRepository.create(
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            user=user,
            tenant=tenant,
            description=description,
            request_method=request_method,
            request_path=request_path,
            request_body=request_body,
            response_status=response_status,
            changes=changes,
            ip_address=ip_address,
            user_agent=user_agent,
            correlation_id=get_correlation_id(),
            metadata=metadata,
        )

    except Exception as e:
        # Don't let audit logging failures break the application
        logger.error(f"Failed to create audit log: {e}")


async def log_login(
    user: User,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    success: bool = True,
) -> None:
    """Log a login attempt."""
    await log_action(
        action=AuditAction.LOGIN if success else AuditAction.LOGIN_FAILED,
        resource_type="auth",
        resource_id=str(user.id) if user else None,
        user=user if success else None,
        tenant=await user.tenant if user else None,
        description=f"{'Successful' if success else 'Failed'} login for {user.email if user else 'unknown'}",
        ip_address=ip_address,
        user_agent=user_agent,
    )


async def log_logout(
    user: User,
    ip_address: Optional[str] = None,
) -> None:
    """Log a logout."""
    await log_action(
        action=AuditAction.LOGOUT,
        resource_type="auth",
        resource_id=str(user.id),
        user=user,
        tenant=await user.tenant,
        description=f"User {user.email} logged out",
        ip_address=ip_address,
    )


async def log_create(
    resource_type: str,
    resource_id: str,
    user: User,
    description: Optional[str] = None,
    data: Optional[Dict[str, Any]] = None,
) -> None:
    """Log a resource creation."""
    await log_action(
        action=AuditAction.CREATE,
        resource_type=resource_type,
        resource_id=resource_id,
        user=user,
        tenant=await user.tenant if user else None,
        description=description or f"Created {resource_type} {resource_id}",
        request_body=data,
    )


async def log_update(
    resource_type: str,
    resource_id: str,
    user: User,
    before: Optional[Dict[str, Any]] = None,
    after: Optional[Dict[str, Any]] = None,
    description: Optional[str] = None,
) -> None:
    """Log a resource update."""
    changes = None
    if before or after:
        changes = {"before": before, "after": after}

    await log_action(
        action=AuditAction.UPDATE,
        resource_type=resource_type,
        resource_id=resource_id,
        user=user,
        tenant=await user.tenant if user else None,
        description=description or f"Updated {resource_type} {resource_id}",
        changes=changes,
    )


async def log_delete(
    resource_type: str,
    resource_id: str,
    user: User,
    description: Optional[str] = None,
) -> None:
    """Log a resource deletion."""
    await log_action(
        action=AuditAction.DELETE,
        resource_type=resource_type,
        resource_id=resource_id,
        user=user,
        tenant=await user.tenant if user else None,
        description=description or f"Deleted {resource_type} {resource_id}",
    )


def audited(
    action: AuditAction,
    resource_type: str,
    get_resource_id: Optional[Callable] = None,
    get_description: Optional[Callable] = None,
):
    """
    Decorator to automatically audit function calls.

    Args:
        action: Audit action type
        resource_type: Type of resource
        get_resource_id: Function to extract resource ID from arguments
        get_description: Function to generate description from arguments/result

    Example:
        @audited(
            action=AuditAction.CREATE,
            resource_type="item",
            get_resource_id=lambda result: str(result.id),
            get_description=lambda result: f"Created item: {result.name}",
        )
        async def create_item(data: ItemCreate, user: User):
            item = await Item.create(**data.dict())
            return item
    """
    def decorator(func: Callable):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            result = await func(*args, **kwargs)

            # Extract resource ID
            resource_id = None
            if get_resource_id:
                try:
                    resource_id = get_resource_id(result)
                except Exception:
                    pass

            # Extract description
            description = None
            if get_description:
                try:
                    description = get_description(result)
                except Exception:
                    pass

            # Extract user from kwargs
            user = kwargs.get("user") or kwargs.get("current_user")

            await log_action(
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                user=user,
                description=description,
            )

            return result

        return wrapper
    return decorator
