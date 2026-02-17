# app/features/privacy/retention_service.py
"""
Data Retention Policy Service.

Automates data retention and purging based on configurable policies.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from tortoise.transactions import in_transaction

from app.features.privacy.model import (
    DataRetentionLog,
    DataRetentionPolicy,
)

logger = logging.getLogger(__name__)


# Default retention policies (can be overridden per tenant)
DEFAULT_RETENTION_POLICIES = [
    {
        "name": "Audit Log Retention",
        "description": "Delete audit logs older than 2 years",
        "data_category": "audit_logs",
        "table_name": "audit_logs",
        "model": "app.features.audit.model.AuditLog",
        "date_field": "created_at",
        "retention_days": 730,  # 2 years
        "action": "delete",
    },
    {
        "name": "Login History Retention",
        "description": "Delete login history older than 1 year",
        "data_category": "login_history",
        "table_name": "login_activities",
        "model": "app.features.security.activity_detection.LoginActivity",
        "date_field": "created_at",
        "retention_days": 365,  # 1 year
        "action": "delete",
    },
    {
        "name": "Session Cleanup",
        "description": "Delete expired sessions older than 30 days",
        "data_category": "sessions",
        "table_name": "user_sessions",
        "model": "app.features.sessions.model.UserSession",
        "date_field": "expires_at",
        "retention_days": 30,
        "action": "delete",
        "extra_filter": {"is_active": False},
    },
    {
        "name": "Notification Cleanup",
        "description": "Delete read notifications older than 90 days",
        "data_category": "notifications",
        "table_name": "notifications",
        "model": "app.features.notifications.model.Notification",
        "date_field": "created_at",
        "retention_days": 90,
        "action": "delete",
        "extra_filter": {"is_read": True},
    },
    {
        "name": "Task Log Retention",
        "description": "Delete completed task logs older than 90 days",
        "data_category": "task_logs",
        "table_name": "task_logs",
        "model": "app.features.task_logs.model.TaskLog",
        "date_field": "created_at",
        "retention_days": 90,
        "action": "delete",
    },
    {
        "name": "DLQ Message Retention",
        "description": "Delete resolved DLQ messages older than 30 days",
        "data_category": "dlq_messages",
        "table_name": "dlq_messages",
        "model": "app.features.task_logs.dlq_model.DLQMessage",
        "date_field": "created_at",
        "retention_days": 30,
        "action": "delete",
        "extra_filter": {"status": "resolved"},
    },
    {
        "name": "Consent Audit Retention",
        "description": "Retain consent audit logs for 7 years (GDPR requirement)",
        "data_category": "consent_audit",
        "table_name": "consent_audit_logs",
        "model": "app.features.privacy.model.ConsentAuditLog",
        "date_field": "created_at",
        "retention_days": 2555,  # 7 years
        "action": "delete",
    },
    {
        "name": "Security Alert Cleanup",
        "description": "Delete resolved security alerts older than 1 year",
        "data_category": "security_alerts",
        "table_name": "security_alerts",
        "model": "app.features.security.activity_detection.SecurityAlert",
        "date_field": "created_at",
        "retention_days": 365,
        "action": "delete",
        "extra_filter": {"is_resolved": True},
    },
    {
        "name": "Data Export Cleanup",
        "description": "Delete expired data export files",
        "data_category": "data_exports",
        "table_name": "data_subject_requests",
        "model": "app.features.privacy.model.DataSubjectRequest",
        "date_field": "export_file_expires_at",
        "retention_days": 0,  # Delete when expired
        "action": "anonymize",  # Keep record, remove file reference
        "anonymize_fields": ["export_file_path"],
    },
    {
        "name": "Webhook Event Retention",
        "description": "Delete webhook events older than 30 days",
        "data_category": "webhook_events",
        "table_name": "webhook_events",
        "model": "app.features.webhooks.model.WebhookEvent",
        "date_field": "created_at",
        "retention_days": 30,
        "action": "delete",
    },
]


class RetentionService:
    """
    Service for executing data retention policies.

    Supports:
    - Configurable retention periods per data type
    - Multiple actions: delete, anonymize, archive
    - Per-tenant policy customization
    - Execution logging and auditing
    """

    @classmethod
    async def initialize_default_policies(cls, tenant_id: int) -> list[DataRetentionPolicy]:
        """
        Initialize default retention policies for a tenant.

        Args:
            tenant_id: Tenant ID

        Returns:
            List of created policies
        """
        policies = []

        for policy_def in DEFAULT_RETENTION_POLICIES:
            existing = await DataRetentionPolicy.get_or_none(
                tenant_id=tenant_id,
                data_category=policy_def["data_category"],
                table_name=policy_def.get("table_name"),
            )

            if not existing:
                policy = await DataRetentionPolicy.create(
                    tenant_id=tenant_id,
                    name=policy_def["name"],
                    description=policy_def["description"],
                    data_category=policy_def["data_category"],
                    table_name=policy_def.get("table_name"),
                    retention_days=policy_def["retention_days"],
                    action=policy_def["action"],
                    is_active=True,
                )
                policies.append(policy)
                logger.info(
                    f"Created retention policy: {policy.name} for tenant {tenant_id}"
                )

        return policies

    @classmethod
    async def execute_all_policies(cls, tenant_id: Optional[int] = None) -> dict[str, Any]:
        """
        Execute all active retention policies.

        Args:
            tenant_id: Optional tenant ID to filter policies

        Returns:
            Summary of execution results
        """
        query = DataRetentionPolicy.filter(is_active=True)
        if tenant_id:
            query = query.filter(tenant_id=tenant_id)

        policies = await query.all()

        results = {
            "executed": 0,
            "succeeded": 0,
            "failed": 0,
            "total_records_processed": 0,
            "details": [],
        }

        for policy in policies:
            try:
                policy_result = await cls.execute_policy(policy.id)
                results["executed"] += 1
                results["succeeded"] += 1
                results["total_records_processed"] += policy_result.get("records_processed", 0)
                results["details"].append({
                    "policy_id": policy.id,
                    "policy_name": policy.name,
                    "success": True,
                    **policy_result,
                })
            except Exception as e:
                logger.error(f"Failed to execute policy {policy.id}: {e}")
                results["executed"] += 1
                results["failed"] += 1
                results["details"].append({
                    "policy_id": policy.id,
                    "policy_name": policy.name,
                    "success": False,
                    "error": str(e),
                })

        logger.info(
            f"Retention execution complete: {results['succeeded']}/{results['executed']} "
            f"policies succeeded, {results['total_records_processed']} records processed"
        )

        return results

    @classmethod
    async def execute_policy(cls, policy_id: int) -> dict[str, Any]:
        """
        Execute a single retention policy.

        Args:
            policy_id: Policy ID

        Returns:
            Execution result dict
        """
        policy = await DataRetentionPolicy.get(id=policy_id)

        if not policy.is_active:
            raise ValueError(f"Policy {policy_id} is not active")

        # Find the policy definition for model info
        policy_def = None
        for pdef in DEFAULT_RETENTION_POLICIES:
            if (pdef["data_category"] == policy.data_category and
                pdef.get("table_name") == policy.table_name):
                policy_def = pdef
                break

        if not policy_def:
            raise ValueError(f"Policy definition not found for {policy.data_category}")

        # Create execution log
        log = await DataRetentionLog.create(
            policy=policy,
            started_at=datetime.now(timezone.utc),
        )

        try:
            # Calculate cutoff date
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=policy.retention_days)

            # Import model
            module_path, class_name = policy_def["model"].rsplit(".", 1)
            module = __import__(module_path, fromlist=[class_name])
            model_class = getattr(module, class_name)

            # Build filter
            date_field = policy_def["date_field"]
            filter_kwargs = {f"{date_field}__lt": cutoff_date}

            # Add extra filters if defined
            if policy_def.get("extra_filter"):
                filter_kwargs.update(policy_def["extra_filter"])

            # Add tenant filter if model supports it
            if hasattr(model_class, "tenant_id"):
                filter_kwargs["tenant_id"] = policy.tenant_id

            # Count records to process
            records_to_process = await model_class.filter(**filter_kwargs).count()

            result = {
                "records_processed": records_to_process,
                "records_deleted": 0,
                "records_anonymized": 0,
                "records_archived": 0,
            }

            if records_to_process == 0:
                # Nothing to do
                log.records_processed = 0
                log.success = True
                log.completed_at = datetime.now(timezone.utc)
                await log.save()

                policy.last_executed_at = datetime.now(timezone.utc)
                policy.last_execution_count = 0
                await policy.save()

                return result

            # Execute based on action type
            if policy.action == "delete":
                deleted = await model_class.filter(**filter_kwargs).delete()
                result["records_deleted"] = deleted
                log.records_deleted = deleted

            elif policy.action == "anonymize":
                anonymize_fields = policy_def.get("anonymize_fields", [])
                records = await model_class.filter(**filter_kwargs).all()

                for record in records:
                    for field in anonymize_fields:
                        if hasattr(record, field):
                            setattr(record, field, None)
                    await record.save()

                result["records_anonymized"] = len(records)
                log.records_anonymized = len(records)

            elif policy.action == "archive":
                # Archive action would move data to cold storage
                # For now, just log as archived (implementation depends on storage)
                result["records_archived"] = records_to_process
                log.records_archived = records_to_process
                logger.warning(
                    f"Archive action not fully implemented for policy {policy_id}"
                )

            # Update log
            log.records_processed = records_to_process
            log.success = True
            log.completed_at = datetime.now(timezone.utc)
            await log.save()

            # Update policy
            policy.last_executed_at = datetime.now(timezone.utc)
            policy.last_execution_count = records_to_process
            await policy.save()

            logger.info(
                f"Policy {policy.name} executed: {records_to_process} records processed"
            )

            return result

        except Exception as e:
            log.success = False
            log.error_message = str(e)
            log.completed_at = datetime.now(timezone.utc)
            await log.save()
            raise

    @classmethod
    async def create_policy(
        cls,
        tenant_id: int,
        name: str,
        data_category: str,
        retention_days: int,
        action: str = "delete",
        table_name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> DataRetentionPolicy:
        """
        Create a custom retention policy.

        Args:
            tenant_id: Tenant ID
            name: Policy name
            data_category: Category of data
            retention_days: Days to retain data
            action: Action to take (delete, anonymize, archive)
            table_name: Specific table (optional)
            description: Policy description

        Returns:
            Created policy
        """
        if action not in ["delete", "anonymize", "archive"]:
            raise ValueError(f"Invalid action: {action}")

        policy = await DataRetentionPolicy.create(
            tenant_id=tenant_id,
            name=name,
            description=description,
            data_category=data_category,
            table_name=table_name,
            retention_days=retention_days,
            action=action,
            is_active=True,
        )

        logger.info(f"Created retention policy: {name} for tenant {tenant_id}")
        return policy

    @classmethod
    async def update_policy(
        cls,
        policy_id: int,
        tenant_id: int,
        **updates,
    ) -> DataRetentionPolicy:
        """
        Update a retention policy.

        Args:
            policy_id: Policy ID
            tenant_id: Tenant ID (for validation)
            **updates: Fields to update

        Returns:
            Updated policy
        """
        policy = await DataRetentionPolicy.get_or_none(
            id=policy_id,
            tenant_id=tenant_id,
        )

        if not policy:
            raise ValueError("Policy not found")

        allowed_fields = ["name", "description", "retention_days", "action", "is_active"]
        for field, value in updates.items():
            if field in allowed_fields:
                setattr(policy, field, value)

        await policy.save()
        return policy

    @classmethod
    async def get_policies(
        cls,
        tenant_id: int,
        include_inactive: bool = False,
    ) -> list[DataRetentionPolicy]:
        """
        Get retention policies for a tenant.

        Args:
            tenant_id: Tenant ID
            include_inactive: Include inactive policies

        Returns:
            List of policies
        """
        query = DataRetentionPolicy.filter(tenant_id=tenant_id)

        if not include_inactive:
            query = query.filter(is_active=True)

        return await query.order_by("data_category").all()

    @classmethod
    async def get_policy_history(
        cls,
        policy_id: int,
        limit: int = 20,
    ) -> list[DataRetentionLog]:
        """
        Get execution history for a policy.

        Args:
            policy_id: Policy ID
            limit: Maximum records

        Returns:
            List of execution logs
        """
        return await DataRetentionLog.filter(
            policy_id=policy_id,
        ).order_by("-created_at").limit(limit)

    @classmethod
    async def get_retention_stats(cls, tenant_id: int) -> dict[str, Any]:
        """
        Get retention statistics for a tenant.

        Returns:
            Statistics dict
        """
        policies = await DataRetentionPolicy.filter(tenant_id=tenant_id).all()

        total_deleted = 0
        total_anonymized = 0
        total_archived = 0

        policy_stats = []
        for policy in policies:
            logs = await DataRetentionLog.filter(
                policy_id=policy.id,
                success=True,
            ).all()

            deleted = sum(log.records_deleted for log in logs)
            anonymized = sum(log.records_anonymized for log in logs)
            archived = sum(log.records_archived for log in logs)

            total_deleted += deleted
            total_anonymized += anonymized
            total_archived += archived

            policy_stats.append({
                "policy_id": policy.id,
                "name": policy.name,
                "data_category": policy.data_category,
                "retention_days": policy.retention_days,
                "action": policy.action,
                "is_active": policy.is_active,
                "last_executed": policy.last_executed_at.isoformat() if policy.last_executed_at else None,
                "total_records_deleted": deleted,
                "total_records_anonymized": anonymized,
                "total_records_archived": archived,
            })

        return {
            "total_policies": len(policies),
            "active_policies": sum(1 for p in policies if p.is_active),
            "total_records_deleted": total_deleted,
            "total_records_anonymized": total_anonymized,
            "total_records_archived": total_archived,
            "policies": policy_stats,
        }
