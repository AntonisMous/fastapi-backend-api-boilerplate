# app/features/privacy/v1/routes.py
"""
Privacy and GDPR compliance API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user
from app.features.privacy.consent_service import ConsentService
from app.features.privacy.data_deletion_service import DataDeletionService
from app.features.privacy.data_export_service import DataExportService
from app.features.privacy.model import (
    ConsentType,
    DataRequestStatus,
    DataRequestType,
    DataSubjectRequest,
)
from app.features.privacy.retention_service import RetentionService
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


# ============== Consent Management ==============

class ConsentUpdateRequest(BaseModel):
    """Request to update consent."""
    consent_type: ConsentType
    granted: bool


class BulkConsentRequest(BaseModel):
    """Request to update multiple consents."""
    consents: dict[ConsentType, bool]


@router.get("/consents", summary="Get all consents")
async def get_consents(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get all consent statuses for the current user.

    Returns the status of each consent type including when it was
    granted or revoked.
    """
    consents = await ConsentService.get_all_consents(current_user.id)

    return create_success_response(
        {
            "consents": {
                ct.value: details for ct, details in consents.items()
            },
            "required_consents": [ct.value for ct in ConsentService.REQUIRED_CONSENTS],
        },
        request_id=get_correlation_id(),
    )


@router.post("/consents", summary="Update consent")
async def update_consent(
    payload: ConsentUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Grant or revoke consent for a specific purpose.

    Required consents (terms of service, privacy policy) cannot be revoked.
    To revoke these, users must delete their account.
    """
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    try:
        if payload.granted:
            consent = await ConsentService.grant_consent(
                user_id=current_user.id,
                consent_type=payload.consent_type,
                ip_address=ip_address,
                user_agent=user_agent,
                source="api",
            )
        else:
            consent = await ConsentService.revoke_consent(
                user_id=current_user.id,
                consent_type=payload.consent_type,
                ip_address=ip_address,
                user_agent=user_agent,
                source="api",
            )

        return create_success_response(
            {
                "consent_type": payload.consent_type.value,
                "granted": consent.granted if consent else False,
                "message": "Consent updated successfully",
            },
            request_id=get_correlation_id(),
        )
    except ValueError as e:
        raise ApplicationException(status_code=400, detail=str(e))


@router.post("/consents/bulk", summary="Update multiple consents")
async def update_consents_bulk(
    payload: BulkConsentRequest,
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Update multiple consent settings at once.

    Useful for consent preference pages where users can toggle
    multiple options simultaneously.
    """
    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    try:
        results = await ConsentService.bulk_update_consents(
            user_id=current_user.id,
            consents=payload.consents,
            ip_address=ip_address,
            user_agent=user_agent,
            source="api",
        )

        return create_success_response(
            {
                "updated": {
                    ct.value: c.granted for ct, c in results.items()
                },
                "message": f"Updated {len(results)} consent(s)",
            },
            request_id=get_correlation_id(),
        )
    except ValueError as e:
        raise ApplicationException(status_code=400, detail=str(e))


@router.get("/consents/history", summary="Get consent history")
async def get_consent_history(
    consent_type: Optional[ConsentType] = Query(None),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get audit trail of consent changes.

    Shows when each consent was granted, revoked, or updated.
    Required for GDPR compliance proof.
    """
    history = await ConsentService.get_consent_history(
        user_id=current_user.id,
        consent_type=consent_type,
        limit=limit,
    )

    return create_success_response(
        {
            "history": [
                {
                    "id": h.id,
                    "consent_type": h.consent_type.value,
                    "action": h.action,
                    "previous_value": h.previous_value,
                    "new_value": h.new_value,
                    "policy_version": h.policy_version,
                    "source": h.source,
                    "created_at": h.created_at.isoformat(),
                }
                for h in history
            ],
        },
        request_id=get_correlation_id(),
    )


# ============== Data Export (Right to Access) ==============

@router.post("/export", summary="Request data export")
async def request_data_export(
    request: Request,
    reason: Optional[str] = Query(None, max_length=500),
    current_user: User = Depends(get_current_active_user),
):
    """
    Request an export of all your personal data.

    GDPR Right to Access: You have the right to obtain a copy
    of your personal data. The export will be processed and
    made available for download.

    Processing may take some time depending on data volume.
    """
    ip_address = request.client.host if request.client else None

    try:
        export_request = await DataExportService.create_export_request(
            user_id=current_user.id,
            tenant_id=current_user.tenant_id,
            ip_address=ip_address,
            reason=reason,
        )

        return create_success_response(
            {
                "request_id": export_request.id,
                "status": export_request.status.value,
                "due_date": export_request.due_date.isoformat() if export_request.due_date else None,
                "message": "Data export request created. You will be notified when ready.",
            },
            request_id=get_correlation_id(),
        )
    except ValueError as e:
        raise ApplicationException(status_code=400, detail=str(e))


@router.get("/export/{request_id}", summary="Get export status")
async def get_export_status(
    request_id: int,
    current_user: User = Depends(get_current_active_user),
):
    """
    Check the status of a data export request.

    Once complete, provides a download URL (valid for 7 days).
    """
    export_request = await DataSubjectRequest.get_or_none(
        id=request_id,
        user_id=current_user.id,
        request_type=DataRequestType.EXPORT,
    )

    if not export_request:
        raise ApplicationException(status_code=404, detail="Export request not found")

    download_url = None
    if export_request.status == DataRequestStatus.COMPLETED:
        download_url = await DataExportService.get_export_download_url(
            request_id=request_id,
            user_id=current_user.id,
        )

    return create_success_response(
        {
            "request_id": export_request.id,
            "status": export_request.status.value,
            "created_at": export_request.created_at.isoformat(),
            "completed_at": export_request.completed_at.isoformat() if export_request.completed_at else None,
            "download_url": download_url,
            "expires_at": export_request.export_file_expires_at.isoformat() if export_request.export_file_expires_at else None,
            "error": export_request.error_message,
        },
        request_id=get_correlation_id(),
    )


# ============== Data Deletion (Right to be Forgotten) ==============

class DeletionRequest(BaseModel):
    """Request for data deletion."""
    reason: Optional[str] = Field(None, max_length=500)
    confirm: bool = Field(..., description="Must be true to confirm deletion")


@router.post("/deletion", summary="Request data deletion")
async def request_data_deletion(
    payload: DeletionRequest,
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Request deletion of all your personal data.

    GDPR Right to be Forgotten: You have the right to have your
    personal data erased. This action is irreversible.

    Your data will be either deleted or anonymized depending on
    legal retention requirements.

    **Warning**: This will permanently remove your account and all
    associated data.
    """
    if not payload.confirm:
        raise ApplicationException(
            status_code=400,
            detail="You must confirm the deletion by setting confirm=true",
        )

    ip_address = request.client.host if request.client else None

    try:
        deletion_request = await DataDeletionService.create_deletion_request(
            user_id=current_user.id,
            tenant_id=current_user.tenant_id,
            ip_address=ip_address,
            reason=payload.reason,
        )

        return create_success_response(
            {
                "request_id": deletion_request.id,
                "status": deletion_request.status.value,
                "due_date": deletion_request.due_date.isoformat() if deletion_request.due_date else None,
                "message": "Data deletion request created. Your data will be processed for deletion.",
            },
            request_id=get_correlation_id(),
        )
    except ValueError as e:
        raise ApplicationException(status_code=400, detail=str(e))


@router.get("/deletion/{request_id}", summary="Get deletion status")
async def get_deletion_status(
    request_id: int,
    current_user: User = Depends(get_current_active_user),
):
    """
    Check the status of a data deletion request.
    """
    deletion_request = await DataSubjectRequest.get_or_none(
        id=request_id,
        user_id=current_user.id,
        request_type=DataRequestType.DELETION,
    )

    if not deletion_request:
        raise ApplicationException(status_code=404, detail="Deletion request not found")

    return create_success_response(
        {
            "request_id": deletion_request.id,
            "status": deletion_request.status.value,
            "created_at": deletion_request.created_at.isoformat(),
            "completed_at": deletion_request.completed_at.isoformat() if deletion_request.completed_at else None,
            "summary": deletion_request.deletion_summary,
            "error": deletion_request.error_message,
        },
        request_id=get_correlation_id(),
    )


@router.delete("/deletion/{request_id}", summary="Cancel deletion request")
async def cancel_deletion_request(
    request_id: int,
    reason: Optional[str] = Query(None, max_length=500),
    current_user: User = Depends(get_current_active_user),
):
    """
    Cancel a pending data deletion request.

    Can only be cancelled while the request is still pending.
    """
    success = await DataDeletionService.cancel_deletion_request(
        request_id=request_id,
        user_id=current_user.id,
        reason=reason,
    )

    if not success:
        raise ApplicationException(
            status_code=400,
            detail="Request not found or cannot be cancelled",
        )

    return create_success_response(
        {"message": "Deletion request cancelled"},
        request_id=get_correlation_id(),
    )


# ============== Data Subject Requests ==============

@router.get("/requests", summary="Get all data requests")
async def get_data_requests(
    status: Optional[DataRequestStatus] = Query(None),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get all data subject requests (export and deletion).

    Shows the history of GDPR requests you've made.
    """
    query = DataSubjectRequest.filter(user_id=current_user.id)

    if status:
        query = query.filter(status=status)

    requests = await query.order_by("-created_at").limit(limit)

    return create_success_response(
        {
            "requests": [
                {
                    "id": r.id,
                    "request_type": r.request_type.value,
                    "status": r.status.value,
                    "reason": r.reason,
                    "created_at": r.created_at.isoformat(),
                    "due_date": r.due_date.isoformat() if r.due_date else None,
                    "completed_at": r.completed_at.isoformat() if r.completed_at else None,
                }
                for r in requests
            ],
        },
        request_id=get_correlation_id(),
    )


# ============== Data Retention (Admin) ==============

@router.get("/retention/policies", summary="Get retention policies (Admin)")
async def get_retention_policies(
    include_inactive: bool = Query(False),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get data retention policies for the tenant.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    policies = await RetentionService.get_policies(
        tenant_id=current_user.tenant_id,
        include_inactive=include_inactive,
    )

    return create_success_response(
        {
            "policies": [
                {
                    "id": p.id,
                    "name": p.name,
                    "description": p.description,
                    "data_category": p.data_category,
                    "table_name": p.table_name,
                    "retention_days": p.retention_days,
                    "action": p.action,
                    "is_active": p.is_active,
                    "last_executed_at": p.last_executed_at.isoformat() if p.last_executed_at else None,
                    "last_execution_count": p.last_execution_count,
                }
                for p in policies
            ],
        },
        request_id=get_correlation_id(),
    )


@router.post("/retention/policies/initialize", summary="Initialize default policies (Admin)")
async def initialize_retention_policies(
    current_user: User = Depends(get_current_active_user),
):
    """
    Initialize default data retention policies for the tenant.

    Creates standard policies for audit logs, sessions, notifications, etc.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    policies = await RetentionService.initialize_default_policies(
        tenant_id=current_user.tenant_id,
    )

    return create_success_response(
        {
            "created": len(policies),
            "policies": [p.name for p in policies],
            "message": f"Initialized {len(policies)} retention policies",
        },
        request_id=get_correlation_id(),
    )


class RetentionPolicyCreate(BaseModel):
    """Create a custom retention policy."""
    name: str = Field(..., max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    data_category: str = Field(..., max_length=50)
    table_name: Optional[str] = Field(None, max_length=100)
    retention_days: int = Field(..., ge=1)
    action: str = Field("delete", pattern="^(delete|anonymize|archive)$")


@router.post("/retention/policies", summary="Create retention policy (Admin)")
async def create_retention_policy(
    payload: RetentionPolicyCreate,
    current_user: User = Depends(get_current_active_user),
):
    """
    Create a custom data retention policy.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    policy = await RetentionService.create_policy(
        tenant_id=current_user.tenant_id,
        name=payload.name,
        description=payload.description,
        data_category=payload.data_category,
        table_name=payload.table_name,
        retention_days=payload.retention_days,
        action=payload.action,
    )

    return create_success_response(
        {
            "policy_id": policy.id,
            "name": policy.name,
            "message": "Retention policy created",
        },
        request_id=get_correlation_id(),
    )


class RetentionPolicyUpdate(BaseModel):
    """Update a retention policy."""
    name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    retention_days: Optional[int] = Field(None, ge=1)
    action: Optional[str] = Field(None, pattern="^(delete|anonymize|archive)$")
    is_active: Optional[bool] = None


@router.patch("/retention/policies/{policy_id}", summary="Update retention policy (Admin)")
async def update_retention_policy(
    policy_id: int,
    payload: RetentionPolicyUpdate,
    current_user: User = Depends(get_current_active_user),
):
    """
    Update a data retention policy.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    updates = payload.model_dump(exclude_unset=True)

    try:
        policy = await RetentionService.update_policy(
            policy_id=policy_id,
            tenant_id=current_user.tenant_id,
            **updates,
        )

        return create_success_response(
            {
                "policy_id": policy.id,
                "message": "Retention policy updated",
            },
            request_id=get_correlation_id(),
        )
    except ValueError as e:
        raise ApplicationException(status_code=404, detail=str(e))


@router.post("/retention/execute", summary="Execute retention policies (Admin)")
async def execute_retention_policies(
    current_user: User = Depends(get_current_active_user),
):
    """
    Manually execute all active retention policies.

    This is typically run automatically via scheduled task,
    but can be triggered manually.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    results = await RetentionService.execute_all_policies(
        tenant_id=current_user.tenant_id,
    )

    return create_success_response(
        results,
        request_id=get_correlation_id(),
    )


@router.get("/retention/stats", summary="Get retention statistics (Admin)")
async def get_retention_stats(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get data retention statistics.

    Shows how much data has been processed by retention policies.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    stats = await RetentionService.get_retention_stats(
        tenant_id=current_user.tenant_id,
    )

    return create_success_response(
        stats,
        request_id=get_correlation_id(),
    )


# ============== Admin Processing ==============

@router.get("/admin/requests", summary="Get all data requests (Admin)")
async def get_all_data_requests_admin(
    status: Optional[DataRequestStatus] = Query(None),
    request_type: Optional[DataRequestType] = Query(None),
    limit: int = Query(50, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get all data subject requests for the tenant.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    query = DataSubjectRequest.filter(tenant_id=current_user.tenant_id)

    if status:
        query = query.filter(status=status)
    if request_type:
        query = query.filter(request_type=request_type)

    requests = await query.order_by("-created_at").limit(limit).prefetch_related("user")

    return create_success_response(
        {
            "requests": [
                {
                    "id": r.id,
                    "user_id": r.user_id,
                    "request_type": r.request_type.value,
                    "status": r.status.value,
                    "reason": r.reason,
                    "created_at": r.created_at.isoformat(),
                    "due_date": r.due_date.isoformat() if r.due_date else None,
                    "started_at": r.started_at.isoformat() if r.started_at else None,
                    "completed_at": r.completed_at.isoformat() if r.completed_at else None,
                    "processed_by_id": r.processed_by_id,
                }
                for r in requests
            ],
        },
        request_id=get_correlation_id(),
    )


@router.post("/admin/requests/{request_id}/process", summary="Process data request (Admin)")
async def process_data_request_admin(
    request_id: int,
    current_user: User = Depends(get_current_active_user),
):
    """
    Process a pending data subject request.

    Executes the export or deletion as requested by the user.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    request = await DataSubjectRequest.get_or_none(
        id=request_id,
        tenant_id=current_user.tenant_id,
    )

    if not request:
        raise ApplicationException(status_code=404, detail="Request not found")

    try:
        if request.request_type == DataRequestType.EXPORT:
            result = await DataExportService.process_export_request(
                request_id=request_id,
                processed_by_id=current_user.id,
            )
        elif request.request_type == DataRequestType.DELETION:
            result = await DataDeletionService.process_deletion_request(
                request_id=request_id,
                processed_by_id=current_user.id,
            )
        else:
            raise ApplicationException(
                status_code=400,
                detail=f"Unsupported request type: {request.request_type}",
            )

        return create_success_response(
            {
                "request_id": result.id,
                "status": result.status.value,
                "message": "Request processed successfully",
            },
            request_id=get_correlation_id(),
        )
    except ValueError as e:
        raise ApplicationException(status_code=400, detail=str(e))
