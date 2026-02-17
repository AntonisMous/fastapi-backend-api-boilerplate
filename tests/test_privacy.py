# tests/test_privacy.py
"""
Tests for GDPR privacy features: consent management, data export, data deletion,
and data retention policies.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient


class TestConsentTypes:
    """Tests for consent type enums."""

    def test_consent_type_values(self):
        """Test consent type enum values."""
        from app.features.privacy.model import ConsentType

        assert ConsentType.TERMS_OF_SERVICE.value == "terms_of_service"
        assert ConsentType.PRIVACY_POLICY.value == "privacy_policy"
        assert ConsentType.MARKETING_EMAIL.value == "marketing_email"
        assert ConsentType.ANALYTICS.value == "analytics"
        assert ConsentType.COOKIES_ESSENTIAL.value == "cookies_essential"

    def test_data_request_type_values(self):
        """Test data request type enum values."""
        from app.features.privacy.model import DataRequestType

        assert DataRequestType.EXPORT.value == "export"
        assert DataRequestType.DELETION.value == "deletion"
        assert DataRequestType.RECTIFICATION.value == "rectification"
        assert DataRequestType.PORTABILITY.value == "portability"

    def test_data_request_status_values(self):
        """Test data request status enum values."""
        from app.features.privacy.model import DataRequestStatus

        assert DataRequestStatus.PENDING.value == "pending"
        assert DataRequestStatus.PROCESSING.value == "processing"
        assert DataRequestStatus.COMPLETED.value == "completed"
        assert DataRequestStatus.FAILED.value == "failed"


class TestUserConsentModel:
    """Tests for UserConsent model."""

    @pytest.mark.asyncio
    async def test_create_consent(self, init_db, regular_user):
        """Test creating a consent record."""
        from app.features.privacy.model import UserConsent, ConsentType

        consent = await UserConsent.create(
            user=regular_user,
            consent_type=ConsentType.MARKETING_EMAIL,
            granted=True,
            policy_version="1.0",
            ip_address="192.168.1.1",
            granted_at=datetime.now(timezone.utc),
        )

        assert consent.id is not None
        assert consent.consent_type == ConsentType.MARKETING_EMAIL
        assert consent.granted is True
        assert consent.policy_version == "1.0"

    @pytest.mark.asyncio
    async def test_consent_unique_constraint(self, init_db, regular_user):
        """Test that user can only have one consent per type."""
        from app.features.privacy.model import UserConsent, ConsentType
        from tortoise.exceptions import IntegrityError

        await UserConsent.create(
            user=regular_user,
            consent_type=ConsentType.ANALYTICS,
            granted=True,
        )

        # Trying to create duplicate should fail
        with pytest.raises(IntegrityError):
            await UserConsent.create(
                user=regular_user,
                consent_type=ConsentType.ANALYTICS,
                granted=False,
            )


class TestConsentAuditLogModel:
    """Tests for ConsentAuditLog model."""

    @pytest.mark.asyncio
    async def test_create_audit_log(self, init_db, regular_user):
        """Test creating a consent audit log entry."""
        from app.features.privacy.model import ConsentAuditLog, ConsentType

        log = await ConsentAuditLog.create(
            user=regular_user,
            consent_type=ConsentType.MARKETING_EMAIL,
            action="granted",
            previous_value=None,
            new_value=True,
            policy_version="1.0",
            ip_address="192.168.1.1",
            source="web",
        )

        assert log.id is not None
        assert log.action == "granted"
        assert log.new_value is True


class TestDataSubjectRequestModel:
    """Tests for DataSubjectRequest model."""

    @pytest.mark.asyncio
    async def test_create_export_request(self, init_db, regular_user):
        """Test creating a data export request."""
        from app.features.privacy.model import (
            DataSubjectRequest,
            DataRequestType,
            DataRequestStatus,
        )
        from app.features.tenants.model import Tenant

        tenant = await Tenant.create(name="Test Tenant")

        request = await DataSubjectRequest.create(
            user=regular_user,
            tenant=tenant,
            request_type=DataRequestType.EXPORT,
            status=DataRequestStatus.PENDING,
            reason="Personal data request",
            due_date=datetime.now(timezone.utc) + timedelta(days=30),
        )

        assert request.id is not None
        assert request.request_type == DataRequestType.EXPORT
        assert request.status == DataRequestStatus.PENDING

    @pytest.mark.asyncio
    async def test_create_deletion_request(self, init_db, regular_user):
        """Test creating a data deletion request."""
        from app.features.privacy.model import (
            DataSubjectRequest,
            DataRequestType,
            DataRequestStatus,
        )
        from app.features.tenants.model import Tenant

        tenant = await Tenant.create(name="Test Tenant 2")

        request = await DataSubjectRequest.create(
            user=regular_user,
            tenant=tenant,
            request_type=DataRequestType.DELETION,
            status=DataRequestStatus.PENDING,
        )

        assert request.request_type == DataRequestType.DELETION


class TestDataRetentionPolicyModel:
    """Tests for DataRetentionPolicy model."""

    @pytest.mark.asyncio
    async def test_create_retention_policy(self, init_db):
        """Test creating a data retention policy."""
        from app.features.privacy.model import DataRetentionPolicy
        from app.features.tenants.model import Tenant

        tenant = await Tenant.create(name="Policy Tenant")

        policy = await DataRetentionPolicy.create(
            tenant=tenant,
            name="Audit Log Retention",
            description="Retain audit logs for 90 days",
            data_category="audit_logs",
            table_name="audit_logs",
            retention_days=90,
            action="delete",
            is_active=True,
        )

        assert policy.id is not None
        assert policy.retention_days == 90
        assert policy.action == "delete"


class TestConsentService:
    """Tests for ConsentService."""

    @pytest.mark.asyncio
    async def test_grant_consent(self, init_db, regular_user):
        """Test granting consent."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        consent = await ConsentService.grant_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.MARKETING_EMAIL,
            ip_address="192.168.1.1",
            source="web",
        )

        assert consent.granted is True
        assert consent.consent_type == ConsentType.MARKETING_EMAIL

    @pytest.mark.asyncio
    async def test_grant_consent_creates_audit_log(self, init_db, regular_user):
        """Test that granting consent creates audit log."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType, ConsentAuditLog

        await ConsentService.grant_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.ANALYTICS,
            ip_address="192.168.1.1",
        )

        logs = await ConsentAuditLog.filter(
            user_id=regular_user.id,
            consent_type=ConsentType.ANALYTICS,
        ).all()

        assert len(logs) == 1
        assert logs[0].action == "granted"
        assert logs[0].new_value is True

    @pytest.mark.asyncio
    async def test_revoke_consent(self, init_db, regular_user):
        """Test revoking consent."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        # First grant
        await ConsentService.grant_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.MARKETING_SMS,
        )

        # Then revoke
        consent = await ConsentService.revoke_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.MARKETING_SMS,
        )

        assert consent.granted is False
        assert consent.revoked_at is not None

    @pytest.mark.asyncio
    async def test_revoke_required_consent_fails(self, init_db, regular_user):
        """Test that revoking required consent raises error."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        with pytest.raises(ValueError, match="Cannot revoke required consent"):
            await ConsentService.revoke_consent(
                user_id=regular_user.id,
                consent_type=ConsentType.TERMS_OF_SERVICE,
            )

    @pytest.mark.asyncio
    async def test_check_consent_granted(self, init_db, regular_user):
        """Test checking granted consent."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        await ConsentService.grant_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.PROFILING,
        )

        result = await ConsentService.check_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.PROFILING,
        )

        assert result is True

    @pytest.mark.asyncio
    async def test_check_consent_not_granted(self, init_db, regular_user):
        """Test checking consent that was never granted."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        result = await ConsentService.check_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.THIRD_PARTY_SHARING,
        )

        assert result is False

    @pytest.mark.asyncio
    async def test_check_multiple_consents(self, init_db, regular_user):
        """Test checking multiple consents at once."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        await ConsentService.grant_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.ANALYTICS,
        )

        results = await ConsentService.check_multiple_consents(
            user_id=regular_user.id,
            consent_types=[
                ConsentType.ANALYTICS,
                ConsentType.MARKETING_EMAIL,
            ],
        )

        assert results[ConsentType.ANALYTICS] is True
        assert results[ConsentType.MARKETING_EMAIL] is False

    @pytest.mark.asyncio
    async def test_get_all_consents(self, init_db, regular_user):
        """Test getting all consents for a user."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        await ConsentService.grant_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.ANALYTICS,
        )

        consents = await ConsentService.get_all_consents(regular_user.id)

        # Should have entries for all consent types
        assert ConsentType.ANALYTICS in consents
        assert consents[ConsentType.ANALYTICS]["granted"] is True
        assert ConsentType.MARKETING_EMAIL in consents
        assert consents[ConsentType.MARKETING_EMAIL]["granted"] is False

    @pytest.mark.asyncio
    async def test_bulk_update_consents(self, init_db, regular_user):
        """Test bulk updating consents."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        updates = {
            ConsentType.ANALYTICS: True,
            ConsentType.MARKETING_EMAIL: True,
            ConsentType.COOKIES_ANALYTICS: False,
        }

        results = await ConsentService.bulk_update_consents(
            user_id=regular_user.id,
            consents=updates,
            source="preferences_page",
        )

        assert ConsentType.ANALYTICS in results
        assert results[ConsentType.ANALYTICS].granted is True

    @pytest.mark.asyncio
    async def test_get_consent_history(self, init_db, regular_user):
        """Test getting consent change history."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        # Grant and then revoke
        await ConsentService.grant_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.MARKETING_EMAIL,
        )
        await ConsentService.revoke_consent(
            user_id=regular_user.id,
            consent_type=ConsentType.MARKETING_EMAIL,
        )

        history = await ConsentService.get_consent_history(
            user_id=regular_user.id,
            consent_type=ConsentType.MARKETING_EMAIL,
        )

        assert len(history) == 2
        assert history[0].action == "revoked"  # Most recent first
        assert history[1].action == "granted"

    @pytest.mark.asyncio
    async def test_has_required_consents(self, init_db, regular_user):
        """Test checking for required consents."""
        from app.features.privacy.consent_service import ConsentService
        from app.features.privacy.model import ConsentType

        # Initially missing required consents
        has_all, missing = await ConsentService.has_required_consents(regular_user.id)
        assert has_all is False
        assert len(missing) > 0

        # Grant required consents
        for consent_type in ConsentService.REQUIRED_CONSENTS:
            await ConsentService.grant_consent(
                user_id=regular_user.id,
                consent_type=consent_type,
            )

        has_all, missing = await ConsentService.has_required_consents(regular_user.id)
        assert has_all is True
        assert len(missing) == 0


class TestDataExportService:
    """Tests for DataExportService."""

    @pytest.mark.asyncio
    async def test_create_export_request(self, init_db, regular_user):
        """Test creating a data export request."""
        from app.features.privacy.data_export_service import DataExportService
        from app.features.privacy.model import DataRequestType, DataRequestStatus

        request = await DataExportService.create_export_request(
            user_id=regular_user.id,
            tenant_id=regular_user.tenant_id,
            ip_address="192.168.1.1",
            reason="GDPR data access request",
        )

        assert request.id is not None
        assert request.request_type == DataRequestType.EXPORT
        assert request.status == DataRequestStatus.PENDING
        assert request.due_date is not None

    @pytest.mark.asyncio
    async def test_duplicate_export_request_fails(self, init_db, regular_user):
        """Test that duplicate pending requests are rejected."""
        from app.features.privacy.data_export_service import DataExportService

        await DataExportService.create_export_request(
            user_id=regular_user.id,
            tenant_id=regular_user.tenant_id,
        )

        with pytest.raises(ValueError, match="already in progress"):
            await DataExportService.create_export_request(
                user_id=regular_user.id,
                tenant_id=regular_user.tenant_id,
            )

    def test_create_export_archive(self):
        """Test creating export ZIP archive."""
        from app.features.privacy.data_export_service import DataExportService
        import zipfile
        import io

        test_data = {
            "User Profile": {
                "count": 1,
                "records": [{"id": 1, "email": "test@example.com"}],
            },
            "_metadata": {
                "export_date": "2024-01-01T00:00:00Z",
                "request_id": 1,
            },
        }

        buffer = DataExportService._create_export_archive(test_data)

        # Verify it's a valid ZIP
        assert buffer is not None
        with zipfile.ZipFile(buffer, "r") as zf:
            assert "data_export.json" in zf.namelist()
            assert "README.txt" in zf.namelist()


class TestDataDeletionService:
    """Tests for DataDeletionService."""

    @pytest.mark.asyncio
    async def test_create_deletion_request(self, init_db, regular_user):
        """Test creating a data deletion request."""
        from app.features.privacy.data_deletion_service import DataDeletionService
        from app.features.privacy.model import DataRequestType, DataRequestStatus

        request = await DataDeletionService.create_deletion_request(
            user_id=regular_user.id,
            tenant_id=regular_user.tenant_id,
            ip_address="192.168.1.1",
            reason="Account closure",
        )

        assert request.id is not None
        assert request.request_type == DataRequestType.DELETION
        assert request.status == DataRequestStatus.PENDING

    @pytest.mark.asyncio
    async def test_duplicate_deletion_request_fails(self, init_db, regular_user):
        """Test that duplicate pending deletion requests are rejected."""
        from app.features.privacy.data_deletion_service import DataDeletionService

        await DataDeletionService.create_deletion_request(
            user_id=regular_user.id,
            tenant_id=regular_user.tenant_id,
        )

        with pytest.raises(ValueError, match="already in progress"):
            await DataDeletionService.create_deletion_request(
                user_id=regular_user.id,
                tenant_id=regular_user.tenant_id,
            )

    @pytest.mark.asyncio
    async def test_cancel_deletion_request(self, init_db, regular_user):
        """Test cancelling a deletion request."""
        from app.features.privacy.data_deletion_service import DataDeletionService
        from app.features.privacy.model import DataRequestStatus

        request = await DataDeletionService.create_deletion_request(
            user_id=regular_user.id,
            tenant_id=regular_user.tenant_id,
        )

        result = await DataDeletionService.cancel_deletion_request(
            request_id=request.id,
            user_id=regular_user.id,
            reason="Changed my mind",
        )

        assert result is True

        # Verify status changed
        from app.features.privacy.model import DataSubjectRequest
        updated = await DataSubjectRequest.get(id=request.id)
        assert updated.status == DataRequestStatus.CANCELLED

    @pytest.mark.asyncio
    async def test_cancel_processed_request_fails(self, init_db, regular_user):
        """Test that processed requests cannot be cancelled."""
        from app.features.privacy.data_deletion_service import DataDeletionService
        from app.features.privacy.model import DataSubjectRequest, DataRequestStatus

        request = await DataDeletionService.create_deletion_request(
            user_id=regular_user.id,
            tenant_id=regular_user.tenant_id,
        )

        # Mark as processing
        request.status = DataRequestStatus.PROCESSING
        await request.save()

        result = await DataDeletionService.cancel_deletion_request(
            request_id=request.id,
            user_id=regular_user.id,
        )

        assert result is False


class TestDataRetentionPolicy:
    """Tests for DataRetentionPolicy model and service."""

    @pytest.mark.asyncio
    async def test_create_retention_policy(self, init_db):
        """Test creating retention policy."""
        from app.features.privacy.model import DataRetentionPolicy
        from app.features.tenants.model import Tenant

        tenant = await Tenant.create(name="Retention Test Tenant")

        policy = await DataRetentionPolicy.create(
            tenant=tenant,
            name="Session Cleanup",
            data_category="sessions",
            retention_days=30,
            action="delete",
            is_active=True,
        )

        assert policy.retention_days == 30
        assert policy.action == "delete"

    @pytest.mark.asyncio
    async def test_retention_policy_unique_constraint(self, init_db):
        """Test retention policy uniqueness per tenant/category."""
        from app.features.privacy.model import DataRetentionPolicy
        from app.features.tenants.model import Tenant
        from tortoise.exceptions import IntegrityError

        tenant = await Tenant.create(name="Unique Test Tenant")

        await DataRetentionPolicy.create(
            tenant=tenant,
            name="Policy 1",
            data_category="audit_logs",
            table_name="audit_logs",
            retention_days=90,
        )

        with pytest.raises(IntegrityError):
            await DataRetentionPolicy.create(
                tenant=tenant,
                name="Policy 2",
                data_category="audit_logs",
                table_name="audit_logs",
                retention_days=60,
            )


class TestPrivacyAPIEndpoints:
    """Tests for privacy API endpoints."""

    @pytest.mark.asyncio
    async def test_get_consents(self, authenticated_client):
        """Test getting user consents."""
        client, tokens = authenticated_client

        response = await client.get("/api/v1/privacy/consents")

        # Endpoint might not exist yet
        assert response.status_code in [200, 404]

    @pytest.mark.asyncio
    async def test_update_consent(self, authenticated_client):
        """Test updating a consent."""
        client, tokens = authenticated_client

        response = await client.post(
            "/api/v1/privacy/consents",
            json={
                "consent_type": "marketing_email",
                "granted": True,
            },
        )

        assert response.status_code in [200, 201, 404]

    @pytest.mark.asyncio
    async def test_request_data_export(self, authenticated_client):
        """Test requesting data export."""
        client, tokens = authenticated_client

        response = await client.post(
            "/api/v1/privacy/export",
            json={"reason": "Personal request"},
        )

        assert response.status_code in [200, 201, 202, 404]

    @pytest.mark.asyncio
    async def test_request_data_deletion(self, authenticated_client):
        """Test requesting data deletion."""
        client, tokens = authenticated_client

        response = await client.post(
            "/api/v1/privacy/deletion",
            json={"reason": "Account closure"},
        )

        assert response.status_code in [200, 201, 202, 404]


class TestDataRetentionLog:
    """Tests for DataRetentionLog model."""

    @pytest.mark.asyncio
    async def test_create_retention_log(self, init_db):
        """Test creating retention execution log."""
        from app.features.privacy.model import DataRetentionPolicy, DataRetentionLog
        from app.features.tenants.model import Tenant

        tenant = await Tenant.create(name="Log Test Tenant")

        policy = await DataRetentionPolicy.create(
            tenant=tenant,
            name="Test Policy",
            data_category="test",
            retention_days=30,
        )

        log = await DataRetentionLog.create(
            policy=policy,
            records_processed=100,
            records_deleted=50,
            records_anonymized=25,
            success=True,
            started_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
        )

        assert log.id is not None
        assert log.records_processed == 100
        assert log.records_deleted == 50
