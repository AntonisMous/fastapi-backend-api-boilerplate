# app/dependencies/api_key_auth.py
"""
API Key authentication dependency for FastAPI.
"""

from typing import Optional

from fastapi import Depends, Header, HTTPException, status, Request

from app.core.custom_logger import get_logger
from app.features.api_keys.model import APIKey, APIKeyScope
from app.features.api_keys.repository import APIKeyRepository
from app.features.tenants.model import Tenant

logger = get_logger(__name__)


async def get_api_key(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None),
) -> Optional[APIKey]:
    """
    Extract and validate API key from request headers.

    Supports two header formats:
    - X-API-Key: sk_live_xxxxx
    - Authorization: Bearer sk_live_xxxxx

    Returns None if no API key is provided.
    """
    api_key_value = None

    # Check X-API-Key header first
    if x_api_key:
        api_key_value = x_api_key
    # Fall back to Authorization header with Bearer prefix
    elif authorization and authorization.startswith("Bearer sk_"):
        api_key_value = authorization[7:]  # Remove "Bearer " prefix

    if not api_key_value:
        return None

    # Validate the key
    api_key = await APIKeyRepository.validate_key(api_key_value)

    if api_key:
        # Record usage
        ip_address = request.client.host if request.client else None
        await api_key.record_usage(ip_address)

    return api_key


async def require_api_key(
    api_key: Optional[APIKey] = Depends(get_api_key),
) -> APIKey:
    """
    Require a valid API key for the endpoint.

    Use this as a dependency when the endpoint only accepts API key auth.
    """
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return api_key


async def get_tenant_from_api_key(
    api_key: APIKey = Depends(require_api_key),
) -> Tenant:
    """Get the tenant associated with an API key."""
    return await api_key.tenant


def require_api_key_scope(scope: APIKeyScope):
    """
    Dependency factory for requiring a specific API key scope.

    Example:
        @router.post("/items")
        async def create_item(
            api_key: APIKey = Depends(require_api_key_scope(APIKeyScope.WRITE)),
        ):
            ...
    """
    async def dependency(api_key: APIKey = Depends(require_api_key)) -> APIKey:
        if not api_key.has_scope(scope):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"API key missing required scope: {scope.value}",
            )
        return api_key

    return dependency


class APIKeyOrJWT:
    """
    Dependency that accepts either API key or JWT authentication.

    Useful for endpoints that need to support both human users and
    machine-to-machine communication.

    Example:
        @router.get("/data")
        async def get_data(
            auth: APIKeyOrJWT = Depends(APIKeyOrJWT()),
        ):
            if auth.api_key:
                # Machine client
                tenant = await auth.api_key.tenant
            else:
                # Human user
                user = auth.user
    """

    def __init__(
        self,
        api_key: Optional[APIKey] = None,
        user = None,
        tenant: Optional[Tenant] = None,
    ):
        self.api_key = api_key
        self.user = user
        self.tenant = tenant

    @property
    def is_api_key_auth(self) -> bool:
        """Check if authenticated via API key."""
        return self.api_key is not None

    @property
    def is_user_auth(self) -> bool:
        """Check if authenticated via JWT."""
        return self.user is not None


async def get_api_key_or_jwt(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    authorization: Optional[str] = Header(None),
) -> APIKeyOrJWT:
    """
    Accept either API key or JWT authentication.
    """
    # First, try API key
    api_key = await get_api_key(request, x_api_key, authorization)

    if api_key:
        tenant = await api_key.tenant
        return APIKeyOrJWT(api_key=api_key, tenant=tenant)

    # Fall back to JWT
    from app.dependencies.auth import get_current_active_user, get_current_tenant

    try:
        # Import here to avoid circular imports
        from app.core.security import decode_access_token
        from app.features.users.repository import UserRepository

        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )

        token = authorization[7:]
        payload = decode_access_token(token)

        if not payload:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token",
            )

        user = await UserRepository.get_by_email(payload.get("sub"))

        if not user or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User not found or inactive",
            )

        tenant = await user.tenant

        return APIKeyOrJWT(user=user, tenant=tenant)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Authentication error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication failed",
        )
