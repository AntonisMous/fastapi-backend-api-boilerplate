# app/features/password_policy/model.py
"""
Password policy models.
"""

from tortoise import fields
from tortoise.models import Model


class PasswordHistory(Model):
    """
    Tracks password history for users.

    Used to prevent password reuse within a configurable number of previous passwords.
    """
    id = fields.IntField(pk=True)

    # Link to user
    user = fields.ForeignKeyField("models.User", related_name="password_history", on_delete=fields.CASCADE)

    # Hashed password (same format as user.hashed_password)
    password_hash = fields.CharField(max_length=255)

    # When this password was set
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "password_history"
        ordering = ["-created_at"]

    def __str__(self):
        return f"PasswordHistory(user={self.user_id}, created={self.created_at})"


class PasswordPolicy(Model):
    """
    Per-tenant password policy configuration.

    Allows different password requirements for different tenants.
    """
    id = fields.IntField(pk=True)

    # Link to tenant (one policy per tenant)
    tenant = fields.OneToOneField(
        "models.Tenant",
        related_name="password_policy",
        on_delete=fields.CASCADE,
    )

    # Strength requirements
    min_length = fields.IntField(default=8)
    max_length = fields.IntField(default=128)
    require_uppercase = fields.BooleanField(default=True)
    require_lowercase = fields.BooleanField(default=True)
    require_digit = fields.BooleanField(default=True)
    require_special = fields.BooleanField(default=True)

    # History
    history_count = fields.IntField(default=5)  # Number of previous passwords to check

    # Expiration
    max_age_days = fields.IntField(default=0)  # 0 = never expires
    warning_days = fields.IntField(default=14)  # Days before expiry to warn

    # Breach detection
    check_breached = fields.BooleanField(default=True)  # Check HaveIBeenPwned

    # Lockout
    max_failed_attempts = fields.IntField(default=5)
    lockout_duration_minutes = fields.IntField(default=30)

    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "password_policies"

    def __str__(self):
        return f"PasswordPolicy(tenant={self.tenant_id})"
