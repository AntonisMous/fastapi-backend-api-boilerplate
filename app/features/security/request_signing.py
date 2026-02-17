# app/features/security/request_signing.py
"""
Request signing and verification for high-security API endpoints.

Provides HMAC-based request signing with timestamp validation
and replay protection.
"""

import hashlib
import hmac
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import wraps
from typing import Callable, Optional

from fastapi import HTTPException, Request, status

logger = logging.getLogger(__name__)


@dataclass
class SigningConfig:
    """Configuration for request signing."""
    # Timestamp validation
    max_timestamp_drift_seconds: int = 300  # 5 minutes

    # Replay protection (requires Redis)
    enable_replay_protection: bool = True
    nonce_expiry_seconds: int = 600  # 10 minutes

    # Headers
    signature_header: str = "X-Signature"
    timestamp_header: str = "X-Timestamp"
    nonce_header: str = "X-Nonce"
    key_id_header: str = "X-Key-ID"

    # Algorithm
    algorithm: str = "sha256"


class SignatureError(Exception):
    """Error during signature verification."""
    pass


class RequestSigner:
    """
    Creates and verifies HMAC signatures for API requests.

    Signing process:
    1. Construct canonical string from method, path, timestamp, body
    2. Create HMAC signature using secret key
    3. Include signature, timestamp, and optional nonce in headers

    Verification process:
    1. Check timestamp is within allowed drift
    2. Check nonce hasn't been used (replay protection)
    3. Reconstruct canonical string
    4. Verify HMAC signature matches
    """

    def __init__(self, config: Optional[SigningConfig] = None):
        self.config = config or SigningConfig()
        self._redis = None

    async def _get_redis(self):
        """Get Redis connection for nonce storage."""
        if self._redis is None:
            import redis.asyncio as redis
            from app.core.config import get_settings
            settings = get_settings()
            self._redis = redis.from_url(
                settings.celery_broker_url,
                encoding="utf-8",
                decode_responses=True,
            )
        return self._redis

    def _build_canonical_string(
        self,
        method: str,
        path: str,
        timestamp: str,
        body: Optional[bytes] = None,
        query_string: Optional[str] = None,
    ) -> str:
        """
        Build the canonical string for signing.

        Format:
        METHOD\n
        PATH\n
        QUERY_STRING\n
        TIMESTAMP\n
        BODY_HASH
        """
        parts = [
            method.upper(),
            path,
            query_string or "",
            timestamp,
        ]

        # Add body hash if body exists
        if body:
            body_hash = hashlib.sha256(body).hexdigest()
        else:
            body_hash = hashlib.sha256(b"").hexdigest()

        parts.append(body_hash)

        return "\n".join(parts)

    def sign_request(
        self,
        secret_key: str,
        method: str,
        path: str,
        body: Optional[bytes] = None,
        query_string: Optional[str] = None,
        timestamp: Optional[str] = None,
        nonce: Optional[str] = None,
    ) -> dict[str, str]:
        """
        Sign a request and return headers to include.

        Args:
            secret_key: The signing secret
            method: HTTP method
            path: Request path
            body: Request body bytes
            query_string: Query string (without ?)
            timestamp: Unix timestamp (auto-generated if not provided)
            nonce: Unique request ID (auto-generated if not provided)

        Returns:
            Dict of headers to include in request
        """
        if timestamp is None:
            timestamp = str(int(time.time()))

        if nonce is None:
            nonce = secrets.token_hex(16)

        canonical = self._build_canonical_string(
            method, path, timestamp, body, query_string
        )

        # Create HMAC signature
        signature = hmac.new(
            secret_key.encode(),
            canonical.encode(),
            getattr(hashlib, self.config.algorithm),
        ).hexdigest()

        return {
            self.config.signature_header: signature,
            self.config.timestamp_header: timestamp,
            self.config.nonce_header: nonce,
        }

    async def verify_request(
        self,
        request: Request,
        secret_key: str,
        key_id: Optional[str] = None,
    ) -> bool:
        """
        Verify a signed request.

        Args:
            request: FastAPI Request object
            secret_key: The signing secret to verify against
            key_id: Optional key ID for multi-key setups

        Returns:
            True if signature is valid

        Raises:
            SignatureError if verification fails
        """
        # Get signature from headers
        signature = request.headers.get(self.config.signature_header)
        timestamp = request.headers.get(self.config.timestamp_header)
        nonce = request.headers.get(self.config.nonce_header)

        if not signature:
            raise SignatureError("Missing signature header")

        if not timestamp:
            raise SignatureError("Missing timestamp header")

        # Validate timestamp
        try:
            request_time = int(timestamp)
            current_time = int(time.time())
            drift = abs(current_time - request_time)

            if drift > self.config.max_timestamp_drift_seconds:
                raise SignatureError(
                    f"Timestamp drift too large: {drift}s "
                    f"(max: {self.config.max_timestamp_drift_seconds}s)"
                )
        except ValueError:
            raise SignatureError("Invalid timestamp format")

        # Check for replay (nonce)
        if self.config.enable_replay_protection:
            if not nonce:
                raise SignatureError("Missing nonce header for replay protection")

            is_replay = await self._check_and_record_nonce(nonce)
            if is_replay:
                raise SignatureError("Request replay detected")

        # Read body
        body = await request.body()

        # Build canonical string
        query_string = str(request.url.query) if request.url.query else None
        canonical = self._build_canonical_string(
            request.method,
            request.url.path,
            timestamp,
            body,
            query_string,
        )

        # Verify signature
        expected_signature = hmac.new(
            secret_key.encode(),
            canonical.encode(),
            getattr(hashlib, self.config.algorithm),
        ).hexdigest()

        if not hmac.compare_digest(signature, expected_signature):
            raise SignatureError("Signature verification failed")

        return True

    async def _check_and_record_nonce(self, nonce: str) -> bool:
        """
        Check if nonce was used before and record it.

        Returns:
            True if nonce was already used (replay attack)
        """
        r = await self._get_redis()
        key = f"request_nonce:{nonce}"

        # Try to set with NX (only if not exists)
        was_set = await r.set(
            key,
            "1",
            nx=True,
            ex=self.config.nonce_expiry_seconds,
        )

        # If wasn't set, it already existed (replay)
        return not was_set

    @staticmethod
    def generate_signing_key() -> str:
        """Generate a new signing key."""
        return secrets.token_hex(32)


def require_signed_request(
    get_secret_key: Callable[[Request, Optional[str]], str],
    config: Optional[SigningConfig] = None,
):
    """
    Decorator to require signed requests for an endpoint.

    Args:
        get_secret_key: Async function that returns the secret key for a request
                       Signature: (request, key_id) -> secret_key
        config: Optional signing configuration

    Example:
        async def get_key(request: Request, key_id: Optional[str]) -> str:
            # Look up key in database or config
            return settings.signing_key

        @router.post("/secure-endpoint")
        @require_signed_request(get_key)
        async def secure_endpoint(request: Request):
            # Request signature has been verified
            ...
    """
    signer = RequestSigner(config)

    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # Find request in args or kwargs
            request = None
            for arg in args:
                if isinstance(arg, Request):
                    request = arg
                    break

            if request is None:
                request = kwargs.get("request")

            if request is None:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Request object not found",
                )

            # Get key ID if provided
            key_id = request.headers.get(signer.config.key_id_header)

            # Get secret key
            try:
                secret_key = await get_secret_key(request, key_id)
            except Exception as e:
                logger.warning(f"Failed to get signing key: {e}")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or unknown signing key",
                )

            # Verify signature
            try:
                await signer.verify_request(request, secret_key, key_id)
            except SignatureError as e:
                logger.warning(f"Signature verification failed: {e}")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=str(e),
                )

            return await func(*args, **kwargs)

        return wrapper
    return decorator


# Middleware version for protecting multiple endpoints
class RequestSigningMiddleware:
    """
    Middleware to verify request signatures on specified paths.

    Use this when you want to protect multiple endpoints with
    the same signing configuration.
    """

    def __init__(
        self,
        app,
        paths: list[str],
        get_secret_key: Callable[[Request, Optional[str]], str],
        config: Optional[SigningConfig] = None,
    ):
        self.app = app
        self.paths = paths
        self.get_secret_key = get_secret_key
        self.signer = RequestSigner(config)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        request = Request(scope, receive, send)

        # Check if path requires signature
        if not any(request.url.path.startswith(p) for p in self.paths):
            return await self.app(scope, receive, send)

        # Get key ID
        key_id = request.headers.get(self.signer.config.key_id_header)

        try:
            secret_key = await self.get_secret_key(request, key_id)
            await self.signer.verify_request(request, secret_key, key_id)
        except (SignatureError, Exception) as e:
            from starlette.responses import JSONResponse
            response = JSONResponse(
                status_code=401,
                content={"detail": str(e) if isinstance(e, SignatureError) else "Signature verification failed"},
            )
            return await response(scope, receive, send)

        return await self.app(scope, receive, send)


# Global signer instance
request_signer = RequestSigner()
