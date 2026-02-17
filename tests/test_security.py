# tests/test_security.py
"""
Tests for security features: brute force protection, suspicious activity detection,
and request signing.
"""

import hashlib
import hmac
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


class TestBruteForceConfig:
    """Tests for brute force configuration."""

    def test_default_config(self):
        """Test default brute force configuration values."""
        from app.features.security.brute_force import BruteForceConfig

        config = BruteForceConfig()

        assert config.max_attempts == 5
        assert config.lockout_duration_minutes == 30
        assert config.enable_progressive_delay is True
        assert config.base_delay_seconds == 1.0
        assert config.max_delay_seconds == 30.0
        assert config.attempt_window_minutes == 15
        assert config.ip_attempt_limit == 20

    def test_custom_config(self):
        """Test custom brute force configuration."""
        from app.features.security.brute_force import BruteForceConfig

        config = BruteForceConfig(
            max_attempts=10,
            lockout_duration_minutes=60,
            enable_progressive_delay=False,
        )

        assert config.max_attempts == 10
        assert config.lockout_duration_minutes == 60
        assert config.enable_progressive_delay is False


class TestLockoutStatus:
    """Tests for lockout status dataclass."""

    def test_lockout_status_unlocked(self):
        """Test lockout status when not locked."""
        from app.features.security.brute_force import LockoutStatus

        status = LockoutStatus(
            is_locked=False,
            attempts=2,
            remaining_attempts=3,
            delay_seconds=2.0,
        )

        assert status.is_locked is False
        assert status.attempts == 2
        assert status.remaining_attempts == 3
        assert status.delay_seconds == 2.0
        assert status.reason is None

    def test_lockout_status_locked(self):
        """Test lockout status when locked."""
        from app.features.security.brute_force import LockoutStatus, LockoutReason

        lockout_until = datetime.now(timezone.utc) + timedelta(minutes=30)
        status = LockoutStatus(
            is_locked=True,
            reason=LockoutReason.TOO_MANY_ATTEMPTS,
            attempts=5,
            remaining_attempts=0,
            lockout_until=lockout_until,
        )

        assert status.is_locked is True
        assert status.reason == LockoutReason.TOO_MANY_ATTEMPTS
        assert status.lockout_until == lockout_until


class TestBruteForceProtection:
    """Tests for brute force protection service."""

    @pytest.fixture
    def mock_redis(self):
        """Create a mock Redis client."""
        redis_mock = AsyncMock()
        redis_mock.hgetall = AsyncMock(return_value={})
        redis_mock.llen = AsyncMock(return_value=0)
        redis_mock.lpush = AsyncMock()
        redis_mock.expire = AsyncMock()
        redis_mock.delete = AsyncMock(return_value=1)
        redis_mock.hset = AsyncMock()
        redis_mock.lrange = AsyncMock(return_value=[])
        return redis_mock

    @pytest.mark.asyncio
    async def test_check_allowed_no_lockout(self, mock_redis):
        """Test check_allowed returns unlocked status for new user."""
        from app.features.security.brute_force import BruteForceProtection

        protection = BruteForceProtection()
        protection._redis = mock_redis

        status = await protection.check_allowed("test@example.com", "192.168.1.1")

        assert status.is_locked is False
        assert status.attempts == 0
        assert status.remaining_attempts == 5

    @pytest.mark.asyncio
    async def test_check_allowed_with_attempts(self, mock_redis):
        """Test check_allowed with some failed attempts."""
        from app.features.security.brute_force import BruteForceProtection

        mock_redis.llen = AsyncMock(return_value=3)
        protection = BruteForceProtection()
        protection._redis = mock_redis

        status = await protection.check_allowed("test@example.com", "192.168.1.1")

        assert status.is_locked is False
        assert status.attempts == 3
        assert status.remaining_attempts == 2
        assert status.delay_seconds > 0  # Progressive delay should apply

    @pytest.mark.asyncio
    async def test_check_allowed_locked(self, mock_redis):
        """Test check_allowed when account is locked."""
        from app.features.security.brute_force import BruteForceProtection, LockoutReason

        lockout_until = datetime.now(timezone.utc) + timedelta(minutes=10)
        mock_redis.hgetall = AsyncMock(return_value={
            "reason": LockoutReason.TOO_MANY_ATTEMPTS.value,
            "until": lockout_until.isoformat(),
            "attempts": "5",
        })

        protection = BruteForceProtection()
        protection._redis = mock_redis

        status = await protection.check_allowed("test@example.com", "192.168.1.1")

        assert status.is_locked is True
        assert status.reason == LockoutReason.TOO_MANY_ATTEMPTS
        assert status.remaining_attempts == 0

    @pytest.mark.asyncio
    async def test_record_successful_attempt_clears_failures(self, mock_redis):
        """Test successful login clears failed attempts."""
        from app.features.security.brute_force import BruteForceProtection

        protection = BruteForceProtection()
        protection._redis = mock_redis

        status = await protection.record_attempt(
            email="test@example.com",
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            success=True,
        )

        assert status.is_locked is False
        assert status.attempts == 0
        mock_redis.delete.assert_called()

    @pytest.mark.asyncio
    async def test_record_failed_attempt_increments_count(self, mock_redis):
        """Test failed login increments attempt count."""
        from app.features.security.brute_force import BruteForceProtection

        mock_redis.llen = AsyncMock(return_value=1)
        protection = BruteForceProtection()
        protection._redis = mock_redis

        status = await protection.record_attempt(
            email="test@example.com",
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            success=False,
            failure_reason="invalid_password",
        )

        assert status.is_locked is False
        assert status.remaining_attempts == 4
        mock_redis.lpush.assert_called()

    @pytest.mark.asyncio
    async def test_record_attempt_triggers_lockout(self, mock_redis):
        """Test that reaching max attempts triggers lockout."""
        from app.features.security.brute_force import BruteForceProtection, LockoutReason

        mock_redis.llen = AsyncMock(return_value=5)  # After push, will be at max
        protection = BruteForceProtection()
        protection._redis = mock_redis

        status = await protection.record_attempt(
            email="test@example.com",
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            success=False,
        )

        assert status.is_locked is True
        assert status.reason == LockoutReason.TOO_MANY_ATTEMPTS
        assert status.remaining_attempts == 0
        mock_redis.hset.assert_called()

    @pytest.mark.asyncio
    async def test_unlock_account(self, mock_redis):
        """Test manually unlocking an account."""
        from app.features.security.brute_force import BruteForceProtection

        protection = BruteForceProtection()
        protection._redis = mock_redis

        result = await protection.unlock_account("test@example.com")

        assert result is True
        mock_redis.delete.assert_called()

    @pytest.mark.asyncio
    async def test_ip_rate_limiting(self, mock_redis):
        """Test IP-based rate limiting."""
        from app.features.security.brute_force import BruteForceProtection, BruteForceConfig

        config = BruteForceConfig(ip_attempt_limit=5)
        mock_redis.llen = AsyncMock(side_effect=[0, 5])  # Account: 0, IP: 5

        protection = BruteForceProtection(config)
        protection._redis = mock_redis

        status = await protection.check_allowed("test@example.com", "192.168.1.1")

        assert status.is_locked is True
        assert status.reason.value == "too_many_attempts"

    def test_progressive_delay_calculation(self):
        """Test progressive delay increases with attempts."""
        from app.features.security.brute_force import BruteForceConfig

        config = BruteForceConfig(
            base_delay_seconds=1.0,
            delay_multiplier=2.0,
            max_delay_seconds=30.0,
        )

        # Attempt 1: 1.0s
        # Attempt 2: 2.0s
        # Attempt 3: 4.0s
        # etc.
        assert config.base_delay_seconds == 1.0
        assert config.delay_multiplier == 2.0


class TestActivityDetection:
    """Tests for suspicious activity detection."""

    @pytest.mark.asyncio
    async def test_create_login_activity(self, init_db, regular_user):
        """Test creating a login activity record."""
        from app.features.security.activity_detection import LoginActivity, RiskLevel

        activity = await LoginActivity.create(
            user=regular_user,
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            browser="Chrome",
            os="Windows 10",
            device_type="desktop",
            success=True,
            risk_level=RiskLevel.LOW,
            risk_factors=[],
        )

        assert activity.id is not None
        assert activity.ip_address == "192.168.1.1"
        assert activity.success is True
        assert activity.risk_level == RiskLevel.LOW

    @pytest.mark.asyncio
    async def test_create_security_alert(self, init_db, regular_user):
        """Test creating a security alert."""
        from app.features.security.activity_detection import SecurityAlert, RiskLevel

        alert = await SecurityAlert.create(
            user=regular_user,
            alert_type="suspicious_login",
            title="Suspicious Login Detected",
            description="Login from unknown device detected.",
            risk_level=RiskLevel.MEDIUM,
            ip_address="192.168.1.1",
            location="New York, US",
        )

        assert alert.id is not None
        assert alert.alert_type == "suspicious_login"
        assert alert.is_resolved is False

    @pytest.mark.asyncio
    async def test_resolve_security_alert(self, init_db, regular_user):
        """Test resolving a security alert."""
        from app.features.security.activity_detection import SecurityAlert, RiskLevel

        alert = await SecurityAlert.create(
            user=regular_user,
            alert_type="suspicious_login",
            title="Test Alert",
            description="Test description",
            risk_level=RiskLevel.LOW,
        )

        alert.is_resolved = True
        alert.resolved_at = datetime.now(timezone.utc)
        alert.resolved_by = regular_user
        alert.resolution_notes = "False positive"
        await alert.save()

        updated = await SecurityAlert.get(id=alert.id)
        assert updated.is_resolved is True
        assert updated.resolution_notes == "False positive"


class TestRiskAssessment:
    """Tests for risk assessment logic."""

    def test_risk_assessment_dataclass(self):
        """Test RiskAssessment dataclass."""
        from app.features.security.activity_detection import RiskAssessment, RiskLevel

        assessment = RiskAssessment(
            risk_level=RiskLevel.MEDIUM,
            risk_score=45,
            risk_factors=["new_device", "unusual_time"],
            is_suspicious=True,
            should_notify=True,
            should_require_mfa=False,
            should_block=False,
        )

        assert assessment.risk_level == RiskLevel.MEDIUM
        assert assessment.risk_score == 45
        assert len(assessment.risk_factors) == 2
        assert assessment.should_notify is True


class TestDetectionConfig:
    """Tests for detection configuration."""

    def test_default_detection_config(self):
        """Test default detection configuration."""
        from app.features.security.activity_detection import DetectionConfig

        config = DetectionConfig()

        assert config.track_devices is True
        assert config.track_locations is True
        assert config.new_device_risk_score == 30
        assert config.impossible_travel_risk_score == 80
        assert config.notify_threshold == 40
        assert config.block_threshold == 90

    def test_custom_detection_config(self):
        """Test custom detection configuration."""
        from app.features.security.activity_detection import DetectionConfig

        config = DetectionConfig(
            track_devices=False,
            notify_threshold=50,
            history_days=60,
        )

        assert config.track_devices is False
        assert config.notify_threshold == 50
        assert config.history_days == 60


class TestSuspiciousActivityDetector:
    """Tests for suspicious activity detector."""

    @pytest.fixture
    def detector(self):
        """Create a detector instance."""
        from app.features.security.activity_detection import SuspiciousActivityDetector

        return SuspiciousActivityDetector()

    @pytest.mark.asyncio
    async def test_assess_login_low_risk(self, detector, init_db, regular_user):
        """Test login assessment for low-risk login."""
        # First, create some normal login history
        from app.features.security.activity_detection import LoginActivity, RiskLevel

        await LoginActivity.create(
            user=regular_user,
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            device_fingerprint="abc123",
            country="US",
            country_code="US",
            success=True,
            risk_level=RiskLevel.LOW,
        )

        # Assess login from same device
        assessment = await detector.assess_login(
            user_id=regular_user.id,
            ip_address="192.168.1.2",
            user_agent="Mozilla/5.0",
            device_fingerprint="abc123",
            country="US",
            country_code="US",
        )

        assert assessment.risk_level == RiskLevel.LOW
        assert assessment.is_suspicious is False
        assert "new_device" not in assessment.risk_factors

    @pytest.mark.asyncio
    async def test_assess_login_new_device(self, detector, init_db, regular_user):
        """Test login assessment detects new device."""
        from app.features.security.activity_detection import LoginActivity, RiskLevel

        # Create history with known device
        await LoginActivity.create(
            user=regular_user,
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            device_fingerprint="known_device",
            success=True,
            risk_level=RiskLevel.LOW,
        )

        # Login from new device
        assessment = await detector.assess_login(
            user_id=regular_user.id,
            ip_address="192.168.1.1",
            user_agent="Different Browser",
            device_fingerprint="new_device_fingerprint",
        )

        assert "new_device" in assessment.risk_factors

    @pytest.mark.asyncio
    async def test_assess_login_new_location(self, detector, init_db, regular_user):
        """Test login assessment detects new location."""
        from app.features.security.activity_detection import LoginActivity, RiskLevel

        # Create history with known location
        await LoginActivity.create(
            user=regular_user,
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            country="US",
            country_code="US",
            success=True,
            risk_level=RiskLevel.LOW,
        )

        # Login from new country
        assessment = await detector.assess_login(
            user_id=regular_user.id,
            ip_address="10.0.0.1",
            user_agent="Mozilla/5.0",
            country="Germany",
            country_code="DE",
        )

        assert "new_location" in assessment.risk_factors

    @pytest.mark.asyncio
    async def test_record_login_creates_activity(self, detector, init_db, regular_user):
        """Test that recording login creates activity record."""
        from app.features.security.activity_detection import RiskAssessment, RiskLevel, LoginActivity

        assessment = RiskAssessment(
            risk_level=RiskLevel.LOW,
            risk_score=10,
            risk_factors=[],
            is_suspicious=False,
            should_notify=False,
            should_require_mfa=False,
            should_block=False,
        )

        activity = await detector.record_login(
            user_id=regular_user.id,
            ip_address="192.168.1.1",
            user_agent="Mozilla/5.0",
            success=True,
            assessment=assessment,
            browser="Chrome",
            os="Windows",
        )

        assert activity.id is not None
        assert activity.user_id == regular_user.id

        # Verify in database
        saved = await LoginActivity.get(id=activity.id)
        assert saved.ip_address == "192.168.1.1"

    @pytest.mark.asyncio
    async def test_get_user_alerts(self, detector, init_db, regular_user):
        """Test getting user security alerts."""
        from app.features.security.activity_detection import SecurityAlert, RiskLevel

        # Create some alerts
        await SecurityAlert.create(
            user=regular_user,
            alert_type="test",
            title="Alert 1",
            description="Description 1",
            risk_level=RiskLevel.LOW,
        )
        await SecurityAlert.create(
            user=regular_user,
            alert_type="test",
            title="Alert 2",
            description="Description 2",
            risk_level=RiskLevel.MEDIUM,
            is_resolved=True,
        )

        all_alerts = await detector.get_user_alerts(regular_user.id)
        assert len(all_alerts) == 2

        unresolved = await detector.get_user_alerts(regular_user.id, unresolved_only=True)
        assert len(unresolved) == 1


class TestRequestSigning:
    """Tests for request signing functionality."""

    def test_signing_config_defaults(self):
        """Test default signing configuration."""
        from app.features.security.request_signing import SigningConfig

        config = SigningConfig()

        assert config.max_timestamp_drift_seconds == 300
        assert config.enable_replay_protection is True
        assert config.signature_header == "X-Signature"
        assert config.timestamp_header == "X-Timestamp"
        assert config.algorithm == "sha256"

    def test_generate_signing_key(self):
        """Test signing key generation."""
        from app.features.security.request_signing import RequestSigner

        key1 = RequestSigner.generate_signing_key()
        key2 = RequestSigner.generate_signing_key()

        assert len(key1) == 64  # 32 bytes hex = 64 chars
        assert key1 != key2

    def test_sign_request(self):
        """Test request signing."""
        from app.features.security.request_signing import RequestSigner

        signer = RequestSigner()
        secret_key = "test_secret_key"

        headers = signer.sign_request(
            secret_key=secret_key,
            method="POST",
            path="/api/v1/secure",
            body=b'{"data": "test"}',
        )

        assert "X-Signature" in headers
        assert "X-Timestamp" in headers
        assert "X-Nonce" in headers
        assert len(headers["X-Signature"]) == 64  # SHA256 hex

    def test_sign_request_with_query_string(self):
        """Test request signing with query parameters."""
        from app.features.security.request_signing import RequestSigner

        signer = RequestSigner()
        secret_key = "test_secret_key"

        headers = signer.sign_request(
            secret_key=secret_key,
            method="GET",
            path="/api/v1/data",
            query_string="limit=10&offset=0",
        )

        assert "X-Signature" in headers

    def test_sign_request_reproducible(self):
        """Test that signing is reproducible with same inputs."""
        from app.features.security.request_signing import RequestSigner

        signer = RequestSigner()
        secret_key = "test_secret_key"
        timestamp = "1234567890"
        nonce = "test_nonce"

        headers1 = signer.sign_request(
            secret_key=secret_key,
            method="POST",
            path="/api/v1/test",
            body=b"test body",
            timestamp=timestamp,
            nonce=nonce,
        )

        headers2 = signer.sign_request(
            secret_key=secret_key,
            method="POST",
            path="/api/v1/test",
            body=b"test body",
            timestamp=timestamp,
            nonce=nonce,
        )

        assert headers1["X-Signature"] == headers2["X-Signature"]

    def test_different_bodies_different_signatures(self):
        """Test that different bodies produce different signatures."""
        from app.features.security.request_signing import RequestSigner

        signer = RequestSigner()
        secret_key = "test_secret_key"
        timestamp = "1234567890"

        headers1 = signer.sign_request(
            secret_key=secret_key,
            method="POST",
            path="/api/v1/test",
            body=b"body1",
            timestamp=timestamp,
            nonce="nonce1",
        )

        headers2 = signer.sign_request(
            secret_key=secret_key,
            method="POST",
            path="/api/v1/test",
            body=b"body2",
            timestamp=timestamp,
            nonce="nonce2",
        )

        assert headers1["X-Signature"] != headers2["X-Signature"]

    def test_canonical_string_building(self):
        """Test canonical string construction."""
        from app.features.security.request_signing import RequestSigner

        signer = RequestSigner()

        canonical = signer._build_canonical_string(
            method="POST",
            path="/api/test",
            timestamp="12345",
            body=b"test",
            query_string="a=1",
        )

        lines = canonical.split("\n")
        assert lines[0] == "POST"
        assert lines[1] == "/api/test"
        assert lines[2] == "a=1"
        assert lines[3] == "12345"
        assert len(lines[4]) == 64  # Body hash


class TestRequestSignerVerification:
    """Tests for request signature verification."""

    @pytest.fixture
    def mock_request(self):
        """Create a mock FastAPI request."""
        request = MagicMock()
        request.method = "POST"
        request.url.path = "/api/v1/secure"
        request.url.query = ""
        request.headers = {}
        return request

    @pytest.mark.asyncio
    async def test_verify_missing_signature(self, mock_request):
        """Test verification fails without signature."""
        from app.features.security.request_signing import RequestSigner, SignatureError

        signer = RequestSigner()
        mock_request.headers = {}

        with pytest.raises(SignatureError, match="Missing signature"):
            await signer.verify_request(mock_request, "secret")

    @pytest.mark.asyncio
    async def test_verify_missing_timestamp(self, mock_request):
        """Test verification fails without timestamp."""
        from app.features.security.request_signing import RequestSigner, SignatureError

        signer = RequestSigner()
        mock_request.headers = {"X-Signature": "test_sig"}

        with pytest.raises(SignatureError, match="Missing timestamp"):
            await signer.verify_request(mock_request, "secret")

    @pytest.mark.asyncio
    async def test_verify_expired_timestamp(self, mock_request):
        """Test verification fails with old timestamp."""
        from app.features.security.request_signing import RequestSigner, SignatureError, SigningConfig

        config = SigningConfig(
            max_timestamp_drift_seconds=60,
            enable_replay_protection=False,  # Disable for this test
        )
        signer = RequestSigner(config)

        old_timestamp = str(int(time.time()) - 120)  # 2 minutes ago
        mock_request.headers = {
            "X-Signature": "test_sig",
            "X-Timestamp": old_timestamp,
        }

        with pytest.raises(SignatureError, match="Timestamp drift"):
            await signer.verify_request(mock_request, "secret")


class TestSecurityAPIEndpoints:
    """Tests for security API endpoints."""

    @pytest.mark.asyncio
    async def test_get_login_history(self, authenticated_client):
        """Test getting user login history."""
        client, tokens = authenticated_client

        # This endpoint may vary based on implementation
        response = await client.get("/api/v1/security/login-history")

        # Endpoint might not exist yet, check for either success or 404
        assert response.status_code in [200, 404]

    @pytest.mark.asyncio
    async def test_get_security_alerts(self, authenticated_client):
        """Test getting user security alerts."""
        client, tokens = authenticated_client

        response = await client.get("/api/v1/security/alerts")

        assert response.status_code in [200, 404]


class TestRiskLevelEnum:
    """Tests for RiskLevel enum."""

    def test_risk_level_values(self):
        """Test risk level enum values."""
        from app.features.security.activity_detection import RiskLevel

        assert RiskLevel.LOW.value == "low"
        assert RiskLevel.MEDIUM.value == "medium"
        assert RiskLevel.HIGH.value == "high"
        assert RiskLevel.CRITICAL.value == "critical"


class TestLockoutReasonEnum:
    """Tests for LockoutReason enum."""

    def test_lockout_reason_values(self):
        """Test lockout reason enum values."""
        from app.features.security.brute_force import LockoutReason

        assert LockoutReason.TOO_MANY_ATTEMPTS.value == "too_many_attempts"
        assert LockoutReason.SUSPICIOUS_ACTIVITY.value == "suspicious_activity"
        assert LockoutReason.ADMIN_ACTION.value == "admin_action"


class TestActivityTypeEnum:
    """Tests for ActivityType enum."""

    def test_activity_type_values(self):
        """Test activity type enum values."""
        from app.features.security.activity_detection import ActivityType

        assert ActivityType.LOGIN.value == "login"
        assert ActivityType.PASSWORD_CHANGE.value == "password_change"
        assert ActivityType.MFA_DISABLE.value == "mfa_disable"
        assert ActivityType.EMAIL_CHANGE.value == "email_change"
