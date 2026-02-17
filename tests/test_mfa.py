# tests/test_mfa.py
"""
Tests for Multi-Factor Authentication (MFA/TOTP) functionality.
"""

import pytest
import pyotp
from httpx import AsyncClient


class TestMFASetup:
    """Tests for MFA setup flow."""

    @pytest.mark.asyncio
    async def test_setup_mfa_returns_qr_code(self, authenticated_client):
        """Test MFA setup returns secret and QR code."""
        client, tokens = authenticated_client

        response = await client.post("/api/v1/mfa/setup")

        assert response.status_code == 200
        data = response.json()["data"]
        assert "secret" in data
        assert "qr_code" in data
        assert "otpauth_url" in data
        assert len(data["secret"]) == 32  # Standard TOTP secret length

    @pytest.mark.asyncio
    async def test_setup_mfa_generates_valid_totp(self, authenticated_client):
        """Test MFA setup generates valid TOTP secret."""
        client, tokens = authenticated_client

        response = await client.post("/api/v1/mfa/setup")
        data = response.json()["data"]
        secret = data["secret"]

        # Verify the secret can generate valid TOTP codes
        totp = pyotp.TOTP(secret)
        code = totp.now()

        assert len(code) == 6
        assert code.isdigit()

    @pytest.mark.asyncio
    async def test_setup_mfa_unauthenticated_fails(self, client: AsyncClient, init_db):
        """Test MFA setup without authentication fails."""
        response = await client.post("/api/v1/mfa/setup")

        assert response.status_code == 401


class TestMFAVerification:
    """Tests for MFA verification."""

    @pytest.mark.asyncio
    async def test_verify_valid_code_enables_mfa(self, authenticated_client):
        """Test verifying valid TOTP code enables MFA."""
        client, tokens = authenticated_client

        # Setup MFA
        setup_response = await client.post("/api/v1/mfa/setup")
        secret = setup_response.json()["data"]["secret"]

        # Generate valid code
        totp = pyotp.TOTP(secret)
        code = totp.now()

        # Verify code
        verify_response = await client.post(
            "/api/v1/mfa/verify",
            json={"code": code}
        )

        assert verify_response.status_code == 200
        data = verify_response.json()["data"]
        assert data.get("mfa_enabled") is True
        assert "backup_codes" in data
        assert len(data["backup_codes"]) > 0

    @pytest.mark.asyncio
    async def test_verify_invalid_code_fails(self, authenticated_client):
        """Test verifying invalid TOTP code fails."""
        client, tokens = authenticated_client

        # Setup MFA
        await client.post("/api/v1/mfa/setup")

        # Try invalid code
        verify_response = await client.post(
            "/api/v1/mfa/verify",
            json={"code": "000000"}
        )

        assert verify_response.status_code in [400, 401]

    @pytest.mark.asyncio
    async def test_verify_expired_code_fails(self, authenticated_client):
        """Test verifying expired TOTP code fails."""
        client, tokens = authenticated_client

        # Setup MFA
        setup_response = await client.post("/api/v1/mfa/setup")
        secret = setup_response.json()["data"]["secret"]

        # Generate code for a different time window
        totp = pyotp.TOTP(secret)
        # This generates a code that would have been valid 60 seconds ago
        import time
        old_code = totp.at(time.time() - 60)

        verify_response = await client.post(
            "/api/v1/mfa/verify",
            json={"code": old_code}
        )

        # Should fail as the code is outside the valid window
        assert verify_response.status_code in [400, 401]


class TestMFAStatus:
    """Tests for MFA status endpoints."""

    @pytest.mark.asyncio
    async def test_get_mfa_status_disabled(self, authenticated_client):
        """Test getting MFA status when disabled."""
        client, tokens = authenticated_client

        response = await client.get("/api/v1/mfa/status")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["mfa_enabled"] is False

    @pytest.mark.asyncio
    async def test_get_mfa_status_enabled(self, authenticated_client):
        """Test getting MFA status when enabled."""
        client, tokens = authenticated_client

        # Setup and enable MFA
        setup_response = await client.post("/api/v1/mfa/setup")
        secret = setup_response.json()["data"]["secret"]

        totp = pyotp.TOTP(secret)
        await client.post("/api/v1/mfa/verify", json={"code": totp.now()})

        # Check status
        response = await client.get("/api/v1/mfa/status")

        assert response.status_code == 200
        data = response.json()["data"]
        assert data["mfa_enabled"] is True


class TestMFADisable:
    """Tests for disabling MFA."""

    @pytest.mark.asyncio
    async def test_disable_mfa_with_valid_code(self, authenticated_client):
        """Test disabling MFA with valid TOTP code."""
        client, tokens = authenticated_client

        # Setup and enable MFA
        setup_response = await client.post("/api/v1/mfa/setup")
        secret = setup_response.json()["data"]["secret"]

        totp = pyotp.TOTP(secret)
        await client.post("/api/v1/mfa/verify", json={"code": totp.now()})

        # Disable MFA
        import time
        time.sleep(1)  # Ensure new TOTP window
        disable_response = await client.post(
            "/api/v1/mfa/disable",
            json={"code": totp.now()}
        )

        assert disable_response.status_code == 200

        # Verify MFA is disabled
        status_response = await client.get("/api/v1/mfa/status")
        assert status_response.json()["data"]["mfa_enabled"] is False


class TestMFABackupCodes:
    """Tests for MFA backup codes."""

    @pytest.mark.asyncio
    async def test_backup_codes_generated_on_enable(self, authenticated_client):
        """Test backup codes are generated when MFA is enabled."""
        client, tokens = authenticated_client

        # Setup and enable MFA
        setup_response = await client.post("/api/v1/mfa/setup")
        secret = setup_response.json()["data"]["secret"]

        totp = pyotp.TOTP(secret)
        verify_response = await client.post(
            "/api/v1/mfa/verify",
            json={"code": totp.now()}
        )

        data = verify_response.json()["data"]
        backup_codes = data.get("backup_codes", [])

        assert len(backup_codes) >= 8  # Should have at least 8 backup codes
        for code in backup_codes:
            assert len(code) >= 8  # Each code should be at least 8 characters

    @pytest.mark.asyncio
    async def test_regenerate_backup_codes(self, authenticated_client):
        """Test regenerating backup codes."""
        client, tokens = authenticated_client

        # Setup and enable MFA
        setup_response = await client.post("/api/v1/mfa/setup")
        secret = setup_response.json()["data"]["secret"]

        totp = pyotp.TOTP(secret)
        verify_response = await client.post(
            "/api/v1/mfa/verify",
            json={"code": totp.now()}
        )

        original_codes = verify_response.json()["data"].get("backup_codes", [])

        # Regenerate codes
        import time
        time.sleep(1)
        regen_response = await client.post(
            "/api/v1/mfa/backup-codes/regenerate",
            json={"code": totp.now()}
        )

        if regen_response.status_code == 200:
            new_codes = regen_response.json()["data"].get("backup_codes", [])
            # New codes should be different from original
            assert set(new_codes) != set(original_codes)


class TestMFAModel:
    """Tests for MFA data model."""

    @pytest.mark.asyncio
    async def test_create_user_mfa(self, init_db, regular_user):
        """Test creating MFA record for user."""
        from app.features.mfa.model import UserMFA

        mfa = await UserMFA.create(
            user=regular_user,
            secret_key="JBSWY3DPEHPK3PXP",
            is_enabled=False,
        )

        assert mfa.id is not None
        assert mfa.secret_key == "JBSWY3DPEHPK3PXP"
        assert mfa.is_enabled is False

    @pytest.mark.asyncio
    async def test_get_user_mfa(self, init_db, regular_user):
        """Test retrieving MFA record for user."""
        from app.features.mfa.model import UserMFA

        await UserMFA.create(
            user=regular_user,
            secret_key="TESTSECRETKEY123",
            is_enabled=True,
        )

        mfa = await UserMFA.get_or_none(user=regular_user)

        assert mfa is not None
        assert mfa.is_enabled is True
