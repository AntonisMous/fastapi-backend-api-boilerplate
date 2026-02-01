# app/features/auth/service.py

from datetime import datetime, timedelta, timezone
from typing import Optional, Union

from jose import JWTError

from app.features.users.model import User
from app.features.tenants.service import TenantService
from app.core.security import hash_password, verify_password, create_access_token, create_refresh_token
from app.features.auth.schemas import LoginResponse, TokenPair
from tortoise.exceptions import IntegrityError
from fastapi import HTTPException, status
from tortoise.transactions import in_transaction

# Dummy hash for timing attack prevention - generated once at startup
# This ensures consistent response time whether user exists or not
_DUMMY_HASH = hash_password("dummy-password-for-timing-attack-prevention")

# MFA token validity (short-lived)
MFA_TOKEN_EXPIRE_MINUTES = 5


class AuthService:
    @staticmethod
    async def register_user(
        email: str,
        password: str,
        tenant_name: Optional[str] = None,
    ) -> TokenPair:
        try:
            async with in_transaction():
                tenant = None
                if tenant_name:
                    tenant = await TenantService.create_tenant(tenant_name)

                user = await User.create(
                    email=email.lower(),
                    hashed_password=hash_password(password),
                    is_active=True,
                    tenant_id=tenant.id if tenant else None,
                )
            access_token = create_access_token({"sub": str(user.id)})
            refresh_token = create_refresh_token({"sub": str(user.id)})
            return TokenPair(access_token=access_token, refresh_token=refresh_token)
        except IntegrityError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A user with this email already exists",
            )

    @staticmethod
    async def login_user(email: str, password: str) -> Union[TokenPair, LoginResponse]:
        user = await User.get_or_none(email=email.lower())

        # Always verify password to prevent timing attacks
        # This ensures consistent response time whether user exists or not
        if user:
            password_valid = verify_password(password, user.hashed_password)
        else:
            # Verify against dummy hash to maintain constant time
            verify_password(password, _DUMMY_HASH)
            password_valid = False

        if not user or not password_valid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        # Check if MFA is required
        from app.features.mfa.service import MFAService
        if await MFAService.is_mfa_required(user.id):
            # Create temporary MFA token instead of full tokens
            mfa_token = AuthService._create_mfa_token(user.id)
            return LoginResponse(
                mfa_required=True,
                mfa_token=mfa_token,
            )

        access_token = create_access_token({"sub": str(user.id)})
        refresh_token = create_refresh_token({"sub": str(user.id)})
        return TokenPair(access_token=access_token, refresh_token=refresh_token)

    @staticmethod
    def _create_mfa_token(user_id: int) -> str:
        """Create a temporary token for MFA verification."""
        from app.core.config import get_settings
        from jose import jwt

        settings = get_settings()
        expire = datetime.now(timezone.utc) + timedelta(minutes=MFA_TOKEN_EXPIRE_MINUTES)

        payload = {
            "sub": str(user_id),
            "exp": expire,
            "type": "mfa_pending",
        }

        return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)

    @staticmethod
    async def verify_mfa_and_login(mfa_token: str, code: str) -> TokenPair:
        """Verify MFA code and complete login."""
        from app.core.config import get_settings
        from app.features.mfa.service import MFAService
        from jose import jwt, JWTError

        settings = get_settings()

        try:
            payload = jwt.decode(mfa_token, settings.secret_key, algorithms=[settings.algorithm])

            if payload.get("type") != "mfa_pending":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid MFA token type",
                )

            user_id = int(payload.get("sub"))

        except JWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired MFA token",
            )

        # Verify the MFA code
        if not await MFAService.verify_code(user_id, code):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid MFA code",
            )

        # Check user still exists and is active
        user = await User.get_or_none(id=user_id)
        if not user or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found or inactive",
            )

        # MFA verified, issue full tokens
        access_token = create_access_token({"sub": str(user.id)})
        refresh_token = create_refresh_token({"sub": str(user.id)})
        return TokenPair(access_token=access_token, refresh_token=refresh_token)

    @staticmethod
    async def refresh_tokens(refresh_token: str) -> TokenPair:
        from app.core.security import decode_token

        try:
            payload = decode_token(refresh_token)
            if payload.get("type") != "refresh":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid token type",
                )

            user_id = payload.get("sub")
            user = await User.get_or_none(id=user_id)

            if not user or not user.is_active:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="User not found or inactive",
                )

            new_access_token = create_access_token({"sub": str(user.id)})
            new_refresh_token = create_refresh_token({"sub": str(user.id)})
            return TokenPair(access_token=new_access_token, refresh_token=new_refresh_token)

        except JWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token",
            )
