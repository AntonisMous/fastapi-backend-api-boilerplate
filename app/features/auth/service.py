# app/features/auth/service.py

from typing import Optional

from jose import JWTError

from app.features.users.model import User
from app.features.tenants.service import TenantService
from app.core.security import hash_password, verify_password, create_access_token, create_refresh_token
from app.features.auth.schemas import TokenPair
from tortoise.exceptions import IntegrityError
from fastapi import HTTPException, status
from tortoise.transactions import in_transaction

# Dummy hash for timing attack prevention - generated once at startup
# This ensures consistent response time whether user exists or not
_DUMMY_HASH = hash_password("dummy-password-for-timing-attack-prevention")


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
    async def login_user(email: str, password: str) -> TokenPair:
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
