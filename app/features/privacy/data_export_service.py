# app/features/privacy/data_export_service.py
"""
GDPR Data Export Service (Right to Access).

Exports all user personal data in a portable format.
"""

import io
import json
import logging
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from tortoise.transactions import in_transaction

from app.features.privacy.model import (
    ConsentAuditLog,
    DataRequestStatus,
    DataRequestType,
    DataSubjectRequest,
    UserConsent,
)

logger = logging.getLogger(__name__)


class DataExportService:
    """
    Service for exporting user data (GDPR Right to Access).

    Collects data from all relevant tables and exports
    as a structured JSON file or ZIP archive.
    """

    # Tables/models containing user personal data
    # Format: (model_path, filter_field, fields_to_export)
    DATA_SOURCES = [
        # Core user data
        {
            "name": "User Profile",
            "model": "app.features.users.model.User",
            "filter_field": "id",
            "filter_by_user_id": True,
            "fields": [
                "id", "email", "username", "full_name", "phone_number",
                "is_active", "is_verified", "created_at", "updated_at",
            ],
            "sensitive_fields": ["hashed_password"],  # Excluded
        },
        # Sessions
        {
            "name": "Sessions",
            "model": "app.features.sessions.model.UserSession",
            "filter_field": "user_id",
            "fields": [
                "id", "device_name", "device_type", "browser", "os",
                "ip_address", "location", "last_active_at", "created_at",
            ],
        },
        # Login history
        {
            "name": "Login History",
            "model": "app.features.security.activity_detection.LoginActivity",
            "filter_field": "user_id",
            "fields": [
                "id", "ip_address", "browser", "os", "device_type",
                "country", "city", "success", "risk_level", "created_at",
            ],
        },
        # OAuth accounts
        {
            "name": "Connected Accounts",
            "model": "app.features.oauth.model.SocialAccount",
            "filter_field": "user_id",
            "fields": [
                "id", "provider", "provider_user_id", "email",
                "name", "created_at",
            ],
            "sensitive_fields": ["access_token", "refresh_token"],
        },
        # MFA settings
        {
            "name": "MFA Settings",
            "model": "app.features.mfa.model.UserMFA",
            "filter_field": "user_id",
            "fields": [
                "id", "is_enabled", "method", "created_at", "last_used_at",
            ],
            "sensitive_fields": ["secret_key", "backup_codes"],
        },
        # Notifications
        {
            "name": "Notifications",
            "model": "app.features.notifications.model.Notification",
            "filter_field": "user_id",
            "fields": [
                "id", "title", "message", "notification_type", "category",
                "is_read", "created_at",
            ],
        },
        # API Keys
        {
            "name": "API Keys",
            "model": "app.features.api_keys.model.APIKey",
            "filter_field": "user_id",
            "fields": [
                "id", "name", "prefix", "scopes", "is_active",
                "last_used_at", "expires_at", "created_at",
            ],
            "sensitive_fields": ["key_hash"],
        },
        # Consents
        {
            "name": "Consent Records",
            "model": "app.features.privacy.model.UserConsent",
            "filter_field": "user_id",
            "fields": [
                "id", "consent_type", "granted", "policy_version",
                "granted_at", "revoked_at", "created_at",
            ],
        },
        # Audit logs (user's own actions)
        {
            "name": "Activity Log",
            "model": "app.features.audit.model.AuditLog",
            "filter_field": "user_id",
            "fields": [
                "id", "action", "resource_type", "resource_id",
                "ip_address", "created_at",
            ],
            "limit": 1000,  # Limit audit logs
        },
        # Items (user-created content)
        {
            "name": "Items",
            "model": "app.features.items.model.Item",
            "filter_field": "created_by_id",
            "fields": [
                "id", "name", "description", "status", "created_at", "updated_at",
            ],
        },
        # Files
        {
            "name": "Uploaded Files",
            "model": "app.features.files.model.File",
            "filter_field": "uploaded_by_id",
            "fields": [
                "id", "filename", "original_filename", "content_type",
                "size", "created_at",
            ],
        },
    ]

    @classmethod
    async def create_export_request(
        cls,
        user_id: int,
        tenant_id: int,
        ip_address: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> DataSubjectRequest:
        """
        Create a data export request.

        Args:
            user_id: User requesting export
            tenant_id: Tenant ID
            ip_address: Client IP

        Returns:
            DataSubjectRequest record
        """
        # Check for existing pending request
        existing = await DataSubjectRequest.filter(
            user_id=user_id,
            request_type=DataRequestType.EXPORT,
            status__in=[DataRequestStatus.PENDING, DataRequestStatus.PROCESSING],
        ).first()

        if existing:
            raise ValueError("A data export request is already in progress")

        # GDPR requires response within 30 days
        due_date = datetime.now(timezone.utc) + timedelta(days=30)

        request = await DataSubjectRequest.create(
            user_id=user_id,
            tenant_id=tenant_id,
            request_type=DataRequestType.EXPORT,
            status=DataRequestStatus.PENDING,
            reason=reason,
            ip_address=ip_address,
            due_date=due_date,
        )

        logger.info(f"Data export request created: user={user_id}, request={request.id}")

        return request

    @classmethod
    async def process_export_request(
        cls,
        request_id: int,
        processed_by_id: Optional[int] = None,
    ) -> DataSubjectRequest:
        """
        Process a data export request.

        Args:
            request_id: Request ID to process
            processed_by_id: Admin processing the request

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

        try:
            # Collect all user data
            export_data = await cls._collect_user_data(request.user_id)

            # Add metadata
            export_data["_metadata"] = {
                "export_date": datetime.now(timezone.utc).isoformat(),
                "request_id": request.id,
                "user_id": request.user_id,
                "format_version": "1.0",
            }

            # Create ZIP file with JSON
            zip_buffer = cls._create_export_archive(export_data)

            # Save to file storage (using files feature)
            file_path = await cls._save_export_file(
                request.user_id,
                request.tenant_id,
                zip_buffer,
            )

            # Update request
            request.status = DataRequestStatus.COMPLETED
            request.completed_at = datetime.now(timezone.utc)
            request.export_file_path = file_path
            request.export_file_expires_at = datetime.now(timezone.utc) + timedelta(days=7)
            await request.save()

            logger.info(f"Data export completed: request={request.id}, file={file_path}")

        except Exception as e:
            logger.error(f"Data export failed: request={request.id}, error={e}")
            request.status = DataRequestStatus.FAILED
            request.error_message = str(e)
            await request.save()
            raise

        return request

    @classmethod
    async def _collect_user_data(cls, user_id: int) -> dict[str, Any]:
        """
        Collect all user data from registered sources.

        Args:
            user_id: User ID

        Returns:
            Dict with all collected data
        """
        from tortoise import Tortoise

        export_data = {}

        for source in cls.DATA_SOURCES:
            try:
                # Dynamically import model
                module_path, class_name = source["model"].rsplit(".", 1)
                module = __import__(module_path, fromlist=[class_name])
                model_class = getattr(module, class_name)

                # Build filter
                filter_field = source["filter_field"]
                if source.get("filter_by_user_id"):
                    filter_kwargs = {filter_field: user_id}
                else:
                    filter_kwargs = {filter_field: user_id}

                # Query data
                query = model_class.filter(**filter_kwargs)

                if source.get("limit"):
                    query = query.limit(source["limit"])

                records = await query.all()

                # Extract fields
                fields_to_export = source["fields"]
                sensitive_fields = source.get("sensitive_fields", [])

                data = []
                for record in records:
                    record_data = {}
                    for field in fields_to_export:
                        if field in sensitive_fields:
                            continue
                        value = getattr(record, field, None)
                        # Handle datetime serialization
                        if isinstance(value, datetime):
                            value = value.isoformat()
                        # Handle enums
                        elif hasattr(value, "value"):
                            value = value.value
                        record_data[field] = value
                    data.append(record_data)

                export_data[source["name"]] = {
                    "count": len(data),
                    "records": data,
                }

                logger.debug(
                    f"Collected {len(data)} records from {source['name']} "
                    f"for user {user_id}"
                )

            except Exception as e:
                logger.warning(
                    f"Failed to collect data from {source['name']}: {e}"
                )
                export_data[source["name"]] = {
                    "error": f"Failed to collect: {str(e)}",
                    "count": 0,
                    "records": [],
                }

        return export_data

    @classmethod
    def _create_export_archive(cls, data: dict) -> io.BytesIO:
        """
        Create a ZIP archive containing the export data.

        Args:
            data: Export data dict

        Returns:
            BytesIO buffer with ZIP file
        """
        buffer = io.BytesIO()

        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            # Main data file
            zf.writestr(
                "data_export.json",
                json.dumps(data, indent=2, default=str),
            )

            # Create individual files for each data source
            for name, source_data in data.items():
                if name.startswith("_"):
                    continue
                if isinstance(source_data, dict) and "records" in source_data:
                    filename = f"{name.lower().replace(' ', '_')}.json"
                    zf.writestr(
                        filename,
                        json.dumps(source_data["records"], indent=2, default=str),
                    )

            # Add README
            readme = cls._generate_readme(data)
            zf.writestr("README.txt", readme)

        buffer.seek(0)
        return buffer

    @classmethod
    def _generate_readme(cls, data: dict) -> str:
        """Generate a README file explaining the export."""
        metadata = data.get("_metadata", {})

        readme = f"""
GDPR DATA EXPORT
================

Export Date: {metadata.get('export_date', 'Unknown')}
Request ID: {metadata.get('request_id', 'Unknown')}
User ID: {metadata.get('user_id', 'Unknown')}
Format Version: {metadata.get('format_version', '1.0')}

CONTENTS
--------

This archive contains all personal data associated with your account.

Files included:
- data_export.json: Complete export in JSON format
- Individual JSON files for each data category

DATA CATEGORIES
---------------

"""
        for name, source_data in data.items():
            if name.startswith("_"):
                continue
            if isinstance(source_data, dict):
                count = source_data.get("count", 0)
                readme += f"- {name}: {count} records\n"

        readme += """

NOTES
-----

- Sensitive data (passwords, tokens) has been excluded for security
- Dates are in ISO 8601 format (UTC timezone)
- This export will expire in 7 days

For questions about your data, please contact support.
"""
        return readme

    @classmethod
    async def _save_export_file(
        cls,
        user_id: int,
        tenant_id: int,
        file_buffer: io.BytesIO,
    ) -> str:
        """
        Save export file to storage.

        Args:
            user_id: User ID
            tenant_id: Tenant ID
            file_buffer: File content

        Returns:
            File path/URL
        """
        from app.features.files.service import FileService

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"data_export_{user_id}_{timestamp}.zip"

        # Save using file service
        try:
            file_record = await FileService.save_file(
                tenant_id=tenant_id,
                uploaded_by_id=user_id,
                file_content=file_buffer.read(),
                filename=filename,
                content_type="application/zip",
                category="exports",
            )
            return file_record.file_path
        except Exception:
            # Fallback: save to local filesystem
            import os
            export_dir = f"/tmp/exports/{tenant_id}"
            os.makedirs(export_dir, exist_ok=True)
            file_path = f"{export_dir}/{filename}"
            with open(file_path, "wb") as f:
                file_buffer.seek(0)
                f.write(file_buffer.read())
            return file_path

    @classmethod
    async def get_export_download_url(
        cls,
        request_id: int,
        user_id: int,
    ) -> Optional[str]:
        """
        Get download URL for a completed export.

        Args:
            request_id: Request ID
            user_id: User ID (for validation)

        Returns:
            Download URL or None if not ready
        """
        request = await DataSubjectRequest.get_or_none(
            id=request_id,
            user_id=user_id,
            request_type=DataRequestType.EXPORT,
        )

        if not request:
            return None

        if request.status != DataRequestStatus.COMPLETED:
            return None

        # Check expiration
        if request.export_file_expires_at:
            if datetime.now(timezone.utc) > request.export_file_expires_at:
                return None

        return request.export_file_path
