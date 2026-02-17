# app/features/privacy/data_deletion_service.py
"""
GDPR Data Deletion Service (Right to be Forgotten).

Handles user data deletion and anonymization.
"""

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from tortoise.transactions import in_transaction

from app.features.privacy.model import (
    DataRequestStatus,
    DataRequestType,
    DataSubjectRequest,
)

logger = logging.getLogger(__name__)


class DataDeletionService:
    """
    Service for deleting user data (GDPR Right to be Forgotten).

    Supports two modes:
    1. Hard delete: Completely remove all user data
    2. Anonymize: Replace PII with anonymous values (preserves data structure)

    Some data may be retained for legal/compliance reasons (configurable).
    """

    # Data to hard delete (completely remove)
    HARD_DELETE_SOURCES = [
        {
            "name": "Sessions",
            "model": "app.features.sessions.model.UserSession",
            "filter_field": "user_id",
        },
        {
            "name": "OAuth Accounts",
            "model": "app.features.oauth.model.SocialAccount",
            "filter_field": "user_id",
        },
        {
            "name": "MFA Settings",
            "model": "app.features.mfa.model.UserMFA",
            "filter_field": "user_id",
        },
        {
            "name": "Notifications",
            "model": "app.features.notifications.model.Notification",
            "filter_field": "user_id",
        },
        {
            "name": "Push Tokens",
            "model": "app.features.notifications.model.PushToken",
            "filter_field": "user_id",
        },
        {
            "name": "API Keys",
            "model": "app.features.api_keys.model.APIKey",
            "filter_field": "user_id",
        },
        {
            "name": "Consents",
            "model": "app.features.privacy.model.UserConsent",
            "filter_field": "user_id",
        },
        {
            "name": "Security Alerts",
            "model": "app.features.security.activity_detection.SecurityAlert",
            "filter_field": "user_id",
        },
    ]

    # Data to anonymize (replace PII with anonymous values)
    ANONYMIZE_SOURCES = [
        {
            "name": "Login History",
            "model": "app.features.security.activity_detection.LoginActivity",
            "filter_field": "user_id",
            "anonymize_fields": {
                "ip_address": "0.0.0.0",
                "user_agent": "ANONYMIZED",
                "device_fingerprint": None,
                "city": None,
                "country": "ANONYMIZED",
            },
        },
        {
            "name": "Audit Logs",
            "model": "app.features.audit.model.AuditLog",
            "filter_field": "user_id",
            "anonymize_fields": {
                "ip_address": "0.0.0.0",
                "user_agent": "ANONYMIZED",
            },
            # Keep for compliance (anonymized)
            "retention_reason": "Legal compliance requirement",
        },
        {
            "name": "Consent Audit Logs",
            "model": "app.features.privacy.model.ConsentAuditLog",
            "filter_field": "user_id",
            "anonymize_fields": {
                "ip_address": "0.0.0.0",
                "user_agent": "ANONYMIZED",
            },
            "retention_reason": "GDPR consent proof requirement",
        },
    ]

    # User model anonymization
    USER_ANONYMIZE_FIELDS = {
        "email": lambda uid: f"deleted_{uid}@anonymized.local",
        "username": lambda uid: f"deleted_user_{uid}",
        "full_name": lambda _: "Deleted User",
        "phone_number": lambda _: None,
        "hashed_password": lambda _: "DELETED",
        "is_active": lambda _: False,
        "is_verified": lambda _: False,
    }

    @classmethod
    async def create_deletion_request(
        cls,
        user_id: int,
        tenant_id: int,
        ip_address: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> DataSubjectRequest:
        """
        Create a data deletion request.

        Args:
            user_id: User requesting deletion
            tenant_id: Tenant ID
            ip_address: Client IP
            reason: Reason for deletion (optional)

        Returns:
            DataSubjectRequest record
        """
        # Check for existing pending request
        existing = await DataSubjectRequest.filter(
            user_id=user_id,
            request_type=DataRequestType.DELETION,
            status__in=[DataRequestStatus.PENDING, DataRequestStatus.PROCESSING],
        ).first()

        if existing:
            raise ValueError("A data deletion request is already in progress")

        # GDPR requires response within 30 days
        due_date = datetime.now(timezone.utc) + timedelta(days=30)

        request = await DataSubjectRequest.create(
            user_id=user_id,
            tenant_id=tenant_id,
            request_type=DataRequestType.DELETION,
            status=DataRequestStatus.PENDING,
            reason=reason,
            ip_address=ip_address,
            due_date=due_date,
        )

        logger.info(f"Data deletion request created: user={user_id}, request={request.id}")

        return request

    @classmethod
    async def process_deletion_request(
        cls,
        request_id: int,
        processed_by_id: Optional[int] = None,
        anonymize: bool = True,
    ) -> DataSubjectRequest:
        """
        Process a data deletion request.

        Args:
            request_id: Request ID to process
            processed_by_id: Admin processing the request
            anonymize: If True, anonymize data. If False, hard delete everything.

        Returns:
            Updated DataSubjectRequest
        """
        request = await DataSubjectRequest.get(id=request_id)

        if request.status not in [DataRequestStatus.PENDING, DataRequestStatus.PROCESSING]:
            raise ValueError(f"Request cannot be processed: status={request.status}")

        request.status = DataRequestStatus.PROCESSING
        request.started_at = datetime.now(timezone.utc)
        request.processed_by_id = processed_by_id
        await request.save()

        deletion_summary = {
            "mode": "anonymize" if anonymize else "hard_delete",
            "deleted": {},
            "anonymized": {},
            "retained": {},
            "errors": [],
        }

        try:
            async with in_transaction():
                # Step 1: Hard delete specified data
                for source in cls.HARD_DELETE_SOURCES:
                    try:
                        count = await cls._hard_delete_source(
                            request.user_id,
                            source,
                        )
                        deletion_summary["deleted"][source["name"]] = count
                    except Exception as e:
                        logger.error(f"Failed to delete {source['name']}: {e}")
                        deletion_summary["errors"].append({
                            "source": source["name"],
                            "error": str(e),
                        })

                # Step 2: Anonymize or delete retention data
                for source in cls.ANONYMIZE_SOURCES:
                    try:
                        if anonymize:
                            count = await cls._anonymize_source(
                                request.user_id,
                                source,
                            )
                            deletion_summary["anonymized"][source["name"]] = count
                            if source.get("retention_reason"):
                                deletion_summary["retained"][source["name"]] = {
                                    "count": count,
                                    "reason": source["retention_reason"],
                                }
                        else:
                            count = await cls._hard_delete_source(
                                request.user_id,
                                source,
                            )
                            deletion_summary["deleted"][source["name"]] = count
                    except Exception as e:
                        logger.error(f"Failed to process {source['name']}: {e}")
                        deletion_summary["errors"].append({
                            "source": source["name"],
                            "error": str(e),
                        })

                # Step 3: Delete user files
                try:
                    file_count = await cls._delete_user_files(request.user_id)
                    deletion_summary["deleted"]["Files"] = file_count
                except Exception as e:
                    logger.error(f"Failed to delete files: {e}")
                    deletion_summary["errors"].append({
                        "source": "Files",
                        "error": str(e),
                    })

                # Step 4: Delete or anonymize user items
                try:
                    if anonymize:
                        count = await cls._anonymize_user_items(request.user_id)
                        deletion_summary["anonymized"]["Items"] = count
                    else:
                        count = await cls._delete_user_items(request.user_id)
                        deletion_summary["deleted"]["Items"] = count
                except Exception as e:
                    logger.error(f"Failed to process items: {e}")
                    deletion_summary["errors"].append({
                        "source": "Items",
                        "error": str(e),
                    })

                # Step 5: Anonymize user account (always anonymize, never fully delete)
                try:
                    await cls._anonymize_user(request.user_id)
                    deletion_summary["anonymized"]["User Account"] = 1
                except Exception as e:
                    logger.error(f"Failed to anonymize user: {e}")
                    deletion_summary["errors"].append({
                        "source": "User Account",
                        "error": str(e),
                    })

            # Update request
            request.status = DataRequestStatus.COMPLETED
            request.completed_at = datetime.now(timezone.utc)
            request.deletion_summary = deletion_summary
            await request.save()

            logger.info(
                f"Data deletion completed: request={request.id}, "
                f"deleted={sum(deletion_summary['deleted'].values())}, "
                f"anonymized={sum(deletion_summary['anonymized'].values())}"
            )

        except Exception as e:
            logger.error(f"Data deletion failed: request={request.id}, error={e}")
            request.status = DataRequestStatus.FAILED
            request.error_message = str(e)
            request.deletion_summary = deletion_summary
            await request.save()
            raise

        return request

    @classmethod
    async def _hard_delete_source(
        cls,
        user_id: int,
        source: dict,
    ) -> int:
        """
        Hard delete all records from a source.

        Returns:
            Number of records deleted
        """
        module_path, class_name = source["model"].rsplit(".", 1)
        module = __import__(module_path, fromlist=[class_name])
        model_class = getattr(module, class_name)

        filter_kwargs = {source["filter_field"]: user_id}
        count = await model_class.filter(**filter_kwargs).count()
        await model_class.filter(**filter_kwargs).delete()

        logger.debug(f"Deleted {count} records from {source['name']}")
        return count

    @classmethod
    async def _anonymize_source(
        cls,
        user_id: int,
        source: dict,
    ) -> int:
        """
        Anonymize records in a source.

        Returns:
            Number of records anonymized
        """
        module_path, class_name = source["model"].rsplit(".", 1)
        module = __import__(module_path, fromlist=[class_name])
        model_class = getattr(module, class_name)

        filter_kwargs = {source["filter_field"]: user_id}
        records = await model_class.filter(**filter_kwargs).all()

        count = 0
        for record in records:
            for field, value in source["anonymize_fields"].items():
                if hasattr(record, field):
                    setattr(record, field, value)
            await record.save()
            count += 1

        logger.debug(f"Anonymized {count} records in {source['name']}")
        return count

    @classmethod
    async def _anonymize_user(cls, user_id: int) -> None:
        """
        Anonymize user account.

        The user record is kept but all PII is replaced.
        """
        from app.features.users.model import User

        user = await User.get(id=user_id)

        # Generate unique anonymous identifier
        anonymous_id = hashlib.sha256(
            f"{user_id}:{secrets.token_hex(8)}".encode()
        ).hexdigest()[:12]

        for field, value_func in cls.USER_ANONYMIZE_FIELDS.items():
            if hasattr(user, field):
                setattr(user, field, value_func(anonymous_id))

        await user.save()
        logger.info(f"User {user_id} anonymized")

    @classmethod
    async def _delete_user_files(cls, user_id: int) -> int:
        """
        Delete all files uploaded by user.

        Returns:
            Number of files deleted
        """
        try:
            from app.features.files.model import File
            from app.features.files.service import FileService

            files = await File.filter(uploaded_by_id=user_id).all()
            count = 0

            for file in files:
                try:
                    await FileService.delete_file(file.id)
                    count += 1
                except Exception as e:
                    logger.warning(f"Failed to delete file {file.id}: {e}")
                    # Still delete the record
                    await file.delete()
                    count += 1

            return count
        except Exception as e:
            logger.warning(f"File deletion not available: {e}")
            return 0

    @classmethod
    async def _delete_user_items(cls, user_id: int) -> int:
        """Delete all items created by user."""
        try:
            from app.features.items.model import Item
            count = await Item.filter(created_by_id=user_id).count()
            await Item.filter(created_by_id=user_id).delete()
            return count
        except Exception:
            return 0

    @classmethod
    async def _anonymize_user_items(cls, user_id: int) -> int:
        """Anonymize items created by user (remove personal references)."""
        try:
            from app.features.items.model import Item
            items = await Item.filter(created_by_id=user_id).all()
            count = 0
            for item in items:
                item.created_by_id = None
                await item.save()
                count += 1
            return count
        except Exception:
            return 0

    @classmethod
    async def cancel_deletion_request(
        cls,
        request_id: int,
        user_id: int,
        reason: Optional[str] = None,
    ) -> bool:
        """
        Cancel a pending deletion request.

        Args:
            request_id: Request ID
            user_id: User ID (for validation)
            reason: Cancellation reason

        Returns:
            True if cancelled, False if not found or cannot be cancelled
        """
        request = await DataSubjectRequest.get_or_none(
            id=request_id,
            user_id=user_id,
            request_type=DataRequestType.DELETION,
        )

        if not request:
            return False

        if request.status != DataRequestStatus.PENDING:
            return False

        request.status = DataRequestStatus.CANCELLED
        request.processing_notes = f"Cancelled by user: {reason}" if reason else "Cancelled by user"
        await request.save()

        logger.info(f"Deletion request {request_id} cancelled by user {user_id}")
        return True

    @classmethod
    async def get_deletion_summary(
        cls,
        request_id: int,
        user_id: int,
    ) -> Optional[dict]:
        """
        Get deletion summary for a completed request.

        Returns:
            Deletion summary dict or None
        """
        request = await DataSubjectRequest.get_or_none(
            id=request_id,
            user_id=user_id,
            request_type=DataRequestType.DELETION,
        )

        if not request:
            return None

        return request.deletion_summary
