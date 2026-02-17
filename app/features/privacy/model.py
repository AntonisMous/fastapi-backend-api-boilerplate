# app/features/privacy/model.py
"""
Privacy and consent management models.
"""

from enum import Enum
from tortoise import fields
from tortoise.models import Model


class ConsentType(str, Enum):
    """Types of consent that can be tracked."""
    TERMS_OF_SERVICE = "terms_of_service"
    PRIVACY_POLICY = "privacy_policy"
    MARKETING_EMAIL = "marketing_email"
    MARKETING_SMS = "marketing_sms"
    ANALYTICS = "analytics"
    THIRD_PARTY_SHARING = "third_party_sharing"
    PROFILING = "profiling"
    COOKIES_ESSENTIAL = "cookies_essential"
    COOKIES_FUNCTIONAL = "cookies_functional"
    COOKIES_ANALYTICS = "cookies_analytics"
    COOKIES_MARKETING = "cookies_marketing"


class DataRequestType(str, Enum):
    """Types of data subject requests."""
    EXPORT = "export"  # Right to access
    DELETION = "deletion"  # Right to be forgotten
    RECTIFICATION = "rectification"  # Right to rectification
    PORTABILITY = "portability"  # Right to data portability
    RESTRICTION = "restriction"  # Right to restriction of processing


class DataRequestStatus(str, Enum):
    """Status of a data subject request."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class UserConsent(Model):
    """
    Tracks user consent for various purposes.

    GDPR requires explicit, informed consent for data processing.
    This model maintains an audit trail of all consent changes.
    """
    id = fields.IntField(pk=True)

    user = fields.ForeignKeyField(
        "models.User",
        related_name="consents",
        on_delete=fields.CASCADE,
    )

    # Consent details
    consent_type = fields.CharEnumField(ConsentType, max_length=30)
    granted = fields.BooleanField(default=False)

    # Version tracking (for policy updates)
    policy_version = fields.CharField(max_length=20, null=True)

    # Context of consent
    ip_address = fields.CharField(max_length=45, null=True)
    user_agent = fields.CharField(max_length=500, null=True)

    # Timestamps
    granted_at = fields.DatetimeField(null=True)
    revoked_at = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "user_consents"
        unique_together = (("user_id", "consent_type"),)
        indexes = [
            ("user_id", "consent_type"),
        ]


class ConsentAuditLog(Model):
    """
    Immutable audit log of all consent changes.

    Required for GDPR compliance - must be able to prove
    when and how consent was obtained or withdrawn.
    """
    id = fields.IntField(pk=True)

    user = fields.ForeignKeyField(
        "models.User",
        related_name="consent_audit_logs",
        on_delete=fields.CASCADE,
    )

    consent_type = fields.CharEnumField(ConsentType, max_length=30)
    action = fields.CharField(max_length=20)  # granted, revoked, updated

    # State
    previous_value = fields.BooleanField(null=True)
    new_value = fields.BooleanField()

    # Policy version at time of action
    policy_version = fields.CharField(max_length=20, null=True)

    # Context
    ip_address = fields.CharField(max_length=45, null=True)
    user_agent = fields.CharField(max_length=500, null=True)

    # Additional context (e.g., source: web, mobile, api)
    source = fields.CharField(max_length=50, null=True)
    metadata = fields.JSONField(default=dict)

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "consent_audit_logs"
        ordering = ["-created_at"]


class DataSubjectRequest(Model):
    """
    Tracks GDPR data subject requests.

    Under GDPR, organizations must respond to data subject
    requests within 30 days (extendable to 90 days for complex cases).
    """
    id = fields.IntField(pk=True)

    user = fields.ForeignKeyField(
        "models.User",
        related_name="data_requests",
        on_delete=fields.CASCADE,
    )
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="data_requests",
        on_delete=fields.CASCADE,
    )

    # Request details
    request_type = fields.CharEnumField(DataRequestType, max_length=20)
    status = fields.CharEnumField(DataRequestStatus, max_length=20, default=DataRequestStatus.PENDING)

    # Request context
    reason = fields.TextField(null=True)
    ip_address = fields.CharField(max_length=45, null=True)

    # Processing details
    processed_by = fields.ForeignKeyField(
        "models.User",
        related_name="processed_data_requests",
        null=True,
        on_delete=fields.SET_NULL,
    )
    processing_notes = fields.TextField(null=True)

    # For export requests - file location
    export_file_path = fields.CharField(max_length=500, null=True)
    export_file_expires_at = fields.DatetimeField(null=True)

    # For deletion requests - what was deleted
    deletion_summary = fields.JSONField(null=True)

    # Error tracking
    error_message = fields.TextField(null=True)

    # Timestamps
    created_at = fields.DatetimeField(auto_now_add=True)
    started_at = fields.DatetimeField(null=True)
    completed_at = fields.DatetimeField(null=True)

    # GDPR requires response within 30 days
    due_date = fields.DatetimeField(null=True)

    class Meta:
        table = "data_subject_requests"
        ordering = ["-created_at"]


class DataRetentionPolicy(Model):
    """
    Defines data retention policies for different data types.

    GDPR requires that personal data not be kept longer than necessary.
    """
    id = fields.IntField(pk=True)

    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="retention_policies",
        on_delete=fields.CASCADE,
    )

    # Policy identification
    name = fields.CharField(max_length=100)
    description = fields.TextField(null=True)

    # Target data
    data_category = fields.CharField(max_length=50)  # e.g., "audit_logs", "login_history", "user_data"
    table_name = fields.CharField(max_length=100, null=True)  # Specific table if applicable

    # Retention period
    retention_days = fields.IntField()  # Days to keep data

    # Action after retention period
    action = fields.CharField(max_length=20, default="delete")  # delete, anonymize, archive

    # Policy status
    is_active = fields.BooleanField(default=True)

    # Execution tracking
    last_executed_at = fields.DatetimeField(null=True)
    last_execution_count = fields.IntField(default=0)  # Records affected

    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "data_retention_policies"
        unique_together = (("tenant_id", "data_category", "table_name"),)


class DataRetentionLog(Model):
    """
    Audit log for data retention policy executions.
    """
    id = fields.IntField(pk=True)

    policy = fields.ForeignKeyField(
        "models.DataRetentionPolicy",
        related_name="execution_logs",
        on_delete=fields.CASCADE,
    )

    # Execution details
    records_processed = fields.IntField(default=0)
    records_deleted = fields.IntField(default=0)
    records_anonymized = fields.IntField(default=0)
    records_archived = fields.IntField(default=0)

    # Status
    success = fields.BooleanField(default=True)
    error_message = fields.TextField(null=True)

    # Timing
    started_at = fields.DatetimeField()
    completed_at = fields.DatetimeField(null=True)

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "data_retention_logs"
        ordering = ["-created_at"]
