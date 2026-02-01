# app/features/mfa/v1/routes.py
"""
MFA/2FA API endpoints.
"""

from fastapi import APIRouter, Depends

from app.core.context import get_correlation_id
from app.dependencies.auth import get_current_active_user
from app.features.mfa.schemas import (
    BackupCodesResponse,
    DisableMFARequest,
    MFAEnableResponse,
    MFASetupResponse,
    MFAStatusResponse,
    RegenerateCodesRequest,
    VerifyCodeRequest,
)
from app.features.mfa.service import MFAService
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


@router.get("/status", summary="Get MFA status")
async def get_mfa_status(
    current_user: User = Depends(get_current_active_user),
) -> MFAStatusResponse:
    """
    Get current MFA status for the authenticated user.

    Returns whether MFA is enabled, the method, and backup code info.
    """
    status = await MFAService.get_mfa_status(current_user.id)
    return MFAStatusResponse(**status)


@router.post("/setup", summary="Setup TOTP MFA")
async def setup_mfa(
    current_user: User = Depends(get_current_active_user),
) -> MFASetupResponse:
    """
    Initialize TOTP MFA setup.

    Returns:
    - Secret key for manual entry
    - Provisioning URI for authenticator apps
    - QR code image (base64 encoded)

    After setup, use the /verify endpoint to complete setup.
    """
    result = await MFAService.setup_totp(current_user)
    return MFASetupResponse(**result)


@router.post("/verify", summary="Verify and enable MFA")
async def verify_and_enable(
    payload: VerifyCodeRequest,
    current_user: User = Depends(get_current_active_user),
) -> MFAEnableResponse:
    """
    Verify TOTP code and enable MFA.

    After calling /setup, verify a code from your authenticator app
    to confirm setup and enable MFA.

    Returns backup codes that should be stored securely.
    """
    result = await MFAService.verify_and_enable(current_user.id, payload.code)
    return MFAEnableResponse(**result)


@router.post("/disable", summary="Disable MFA")
async def disable_mfa(
    payload: DisableMFARequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Disable MFA for the authenticated user.

    Requires a valid TOTP code or backup code.
    """
    result = await MFAService.disable_mfa(current_user.id, payload.code)
    return create_success_response(result, request_id=get_correlation_id())


@router.post("/backup-codes/regenerate", summary="Regenerate backup codes")
async def regenerate_backup_codes(
    payload: RegenerateCodesRequest,
    current_user: User = Depends(get_current_active_user),
) -> BackupCodesResponse:
    """
    Generate new backup codes.

    This invalidates all existing backup codes.
    Requires a valid TOTP code (not a backup code).
    """
    result = await MFAService.regenerate_backup_codes(current_user.id, payload.code)
    return BackupCodesResponse(**result)


@router.post("/validate", summary="Validate TOTP code")
async def validate_code(
    payload: VerifyCodeRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Validate a TOTP or backup code.

    Can be used to verify MFA during sensitive operations.
    """
    is_valid = await MFAService.verify_code(current_user.id, payload.code)

    return create_success_response(
        {"valid": is_valid},
        request_id=get_correlation_id(),
    )
