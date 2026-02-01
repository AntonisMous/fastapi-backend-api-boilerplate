# app/features/audit/repository.py
"""
Repository for audit log data access.
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from tortoise.queryset import QuerySet

from app.features.audit.model import AuditLog, AuditAction
from app.features.tenants.model import Tenant
from app.features.users.model import User


class AuditLogRepository:
    """Repository for AuditLog data access."""

    @staticmethod
    async def create(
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
        correlation_id: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AuditLog:
        """Create a new audit log entry."""
        return await AuditLog.create(
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            user=user,
            user_email=user.email if user else None,
            tenant=tenant,
            description=description,
            request_method=request_method,
            request_path=request_path,
            request_body=request_body,
            response_status=response_status,
            changes=changes,
            ip_address=ip_address,
            user_agent=user_agent,
            correlation_id=correlation_id,
            metadata=metadata,
        )

    @staticmethod
    async def get_by_id(log_id: int) -> Optional[AuditLog]:
        """Get audit log by ID."""
        return await AuditLog.get_or_none(id=log_id)

    @staticmethod
    def list_logs(
        tenant: Optional[Tenant] = None,
        user_email: Optional[str] = None,
        action: Optional[AuditAction] = None,
        resource_type: Optional[str] = None,
        resource_id: Optional[str] = None,
        ip_address: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        correlation_id: Optional[str] = None,
    ) -> QuerySet[AuditLog]:
        """List audit logs with filters."""
        query = AuditLog.all()

        if tenant:
            query = query.filter(tenant_id=tenant.id)
        if user_email:
            query = query.filter(user_email__icontains=user_email)
        if action:
            query = query.filter(action=action)
        if resource_type:
            query = query.filter(resource_type=resource_type)
        if resource_id:
            query = query.filter(resource_id=resource_id)
        if ip_address:
            query = query.filter(ip_address=ip_address)
        if start_date:
            query = query.filter(created_at__gte=start_date)
        if end_date:
            query = query.filter(created_at__lte=end_date)
        if correlation_id:
            query = query.filter(correlation_id=correlation_id)

        return query.order_by("-created_at")

    @staticmethod
    async def get_user_activity(
        user_email: str,
        days: int = 30,
    ) -> List[AuditLog]:
        """Get recent activity for a user."""
        start_date = datetime.utcnow() - timedelta(days=days)
        return await AuditLog.filter(
            user_email=user_email,
            created_at__gte=start_date,
        ).order_by("-created_at").all()

    @staticmethod
    async def get_resource_history(
        resource_type: str,
        resource_id: str,
    ) -> List[AuditLog]:
        """Get audit history for a specific resource."""
        return await AuditLog.filter(
            resource_type=resource_type,
            resource_id=resource_id,
        ).order_by("-created_at").all()

    @staticmethod
    async def get_failed_logins(
        ip_address: Optional[str] = None,
        hours: int = 24,
    ) -> List[AuditLog]:
        """Get failed login attempts."""
        start_date = datetime.utcnow() - timedelta(hours=hours)
        query = AuditLog.filter(
            action=AuditAction.LOGIN_FAILED,
            created_at__gte=start_date,
        )

        if ip_address:
            query = query.filter(ip_address=ip_address)

        return await query.order_by("-created_at").all()

    @staticmethod
    async def get_stats(
        tenant: Optional[Tenant] = None,
        days: int = 7,
    ) -> Dict[str, Any]:
        """Get audit log statistics."""
        start_date = datetime.utcnow() - timedelta(days=days)
        query = AuditLog.filter(created_at__gte=start_date)

        if tenant:
            query = query.filter(tenant_id=tenant.id)

        total = await query.count()

        # Count by action
        action_counts = {}
        for action in AuditAction:
            count = await query.filter(action=action).count()
            if count > 0:
                action_counts[action.value] = count

        # Top users by activity
        user_counts = await query.filter(
            user_email__isnull=False
        ).group_by("user_email").values("user_email")

        return {
            "total": total,
            "period_days": days,
            "by_action": action_counts,
            "unique_users": len(user_counts),
        }

    @staticmethod
    async def cleanup_old_logs(days: int = 90) -> int:
        """Delete audit logs older than specified days."""
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        deleted = await AuditLog.filter(created_at__lt=cutoff_date).delete()
        return deleted
