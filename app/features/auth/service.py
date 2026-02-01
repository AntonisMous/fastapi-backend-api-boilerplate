# app/features/auth/service.py

from app.features.users.model import User
from app.core.security import hash_password, verify_password, create_access_token, create_refresh_token
from app.features.auth.schemas import TokenPair
from tortoise.exceptions import IntegrityError
from fastapi import HTTPException, status
from tortoise.transactions import in_transaction


class AuthService:
    @staticmethod
    async def register_user(email: str, password: str) -> TokenPair:
        try:

            async with in_transaction():
                user = await User.create(
                    email=email.lower(),
                    hashed_password=hash_password(password),
                    is_active=True,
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
        if not user or not verify_password(password, user.hashed_password):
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

        except Exception:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token",
            )
