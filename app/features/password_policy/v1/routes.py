# app/features/password_policy/v1/routes.py
"""
Password policy API endpoints.
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends

from app.core.context import get_correlation_id
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.password_policy.service import PasswordPolicyService
from app.features.password_policy.validator import PasswordValidator
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


class ChangePasswordRequest(BaseModel):
    """Request to change password."""
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=1)


class ValidatePasswordRequest(BaseModel):
    """Request to validate a password."""
    password: str = Field(..., min_length=1)


@router.get("/requirements", summary="Get password requirements")
async def get_password_requirements(
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Get password policy requirements for the current tenant.

    Returns human-readable list of requirements.
    """
    info = await PasswordPolicyService.get_policy_info(tenant.id)

    return create_success_response(info, request_id=get_correlation_id())


@router.post("/validate", summary="Validate password strength")
async def validate_password(
    payload: ValidatePasswordRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Validate a password against policy requirements.

    Returns validation result with errors, warnings, and strength score.
    Does NOT check password history (use change endpoint for that).
    """
    result = await PasswordPolicyService.validate_password(
        password=payload.password,
        tenant_id=tenant.id,
        user_id=None,  # Don't check history for validation endpoint
        check_history=False,
    )

    validator = PasswordValidator()
    strength_label = validator.get_strength_label(result.strength_score)

    return create_success_response(
        {
            "valid": result.is_valid,
            "errors": result.errors,
            "warnings": result.warnings,
            "strength": {
                "score": result.strength_score,
                "label": strength_label,
            },
            "breach_count": result.breach_count,
        },
        request_id=get_correlation_id(),
    )


@router.post("/change", summary="Change password")
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Change the current user's password.

    Validates:
    - Current password is correct
    - New password meets policy requirements
    - New password is not in recent history
    - New password is not in known breaches
    """
    result = await PasswordPolicyService.change_password(
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )

    return create_success_response(result, request_id=get_correlation_id())


@router.get("/expiry", summary="Check password expiry")
async def check_password_expiry(
    current_user: User = Depends(get_current_active_user),
):
    """
    Check if the current user's password is expired or expiring soon.

    Returns expiry status if tenant has password expiration enabled.
    """
    result = await PasswordPolicyService.check_password_expiry(current_user)

    return create_success_response(result, request_id=get_correlation_id())
