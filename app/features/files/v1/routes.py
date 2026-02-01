# app/features/files/v1/routes.py
"""
File management API endpoints.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, File, UploadFile, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
import io

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.features.files.model import FileStatus
from app.features.files.service import get_file_service
from app.utils.response import create_success_response

router = APIRouter()


class PresignedUploadRequest(BaseModel):
    """Request for presigned upload URL."""
    filename: str = Field(..., min_length=1, max_length=255)
    content_type: str = Field(..., min_length=1, max_length=100)
    expires_in: int = Field(default=3600, ge=60, le=86400)


class FileUpdateRequest(BaseModel):
    """Request to update file metadata."""
    metadata: Optional[dict] = None
    tags: Optional[List[str]] = None
    is_public: Optional[bool] = None


@router.post("/upload", summary="Upload a file")
async def upload_file(
    file: UploadFile = File(...),
    is_public: bool = Query(False),
    tags: Optional[str] = Query(None, description="Comma-separated tags"),
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Upload a file.

    Files are stored in the configured storage backend (local, S3, or GCS).
    Returns the file metadata including a download URL.
    """
    service = get_file_service()

    # Parse tags
    tag_list = [t.strip() for t in tags.split(",")] if tags else []

    try:
        file_record = await service.upload_file(
            file=file.file,
            filename=file.filename,
            content_type=file.content_type,
            tenant_id=tenant.id,
            user_id=current_user.id,
            tags=tag_list,
            is_public=is_public,
        )

        # Get download URL
        download_url = await service.get_download_url(file_record.id, tenant.id)

        return create_success_response(
            {
                "id": file_record.id,
                "filename": file_record.filename,
                "content_type": file_record.content_type,
                "size": file_record.file_size,
                "size_human": file_record.human_readable_size,
                "status": file_record.status.value,
                "download_url": download_url,
                "is_public": file_record.is_public,
                "tags": file_record.tags,
                "created_at": file_record.created_at.isoformat(),
            },
            request_id=get_correlation_id(),
        )

    except ValueError as e:
        raise ApplicationException(status_code=400, detail=str(e))


@router.post("/presigned-upload", summary="Get presigned upload URL")
async def get_presigned_upload(
    data: PresignedUploadRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Get a presigned URL for direct upload.

    Use this for large files to upload directly to storage (S3/GCS)
    without going through the API server.
    """
    service = get_file_service()

    result = await service.get_upload_url(
        filename=data.filename,
        content_type=data.content_type,
        tenant_id=tenant.id,
        expires_in=data.expires_in,
    )

    return create_success_response(
        result,
        request_id=get_correlation_id(),
    )


@router.get("/", summary="List files")
async def list_files(
    status: Optional[str] = None,
    content_type: Optional[str] = None,
    tags: Optional[str] = Query(None, description="Comma-separated tags to filter"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """List uploaded files for the current tenant."""
    service = get_file_service()

    # Parse status
    file_status = None
    if status:
        try:
            file_status = FileStatus(status)
        except ValueError:
            raise ApplicationException(
                status_code=400,
                detail=f"Invalid status: {status}",
            )

    files = await service.list_files(
        tenant_id=tenant.id,
        status=file_status,
        content_type=content_type,
        limit=limit,
        offset=offset,
    )

    return create_success_response(
        {
            "files": [
                {
                    "id": f.id,
                    "filename": f.filename,
                    "content_type": f.content_type,
                    "size": f.file_size,
                    "size_human": f.human_readable_size,
                    "status": f.status.value,
                    "is_public": f.is_public,
                    "tags": f.tags,
                    "created_at": f.created_at.isoformat(),
                }
                for f in files
            ],
            "limit": limit,
            "offset": offset,
        },
        request_id=get_correlation_id(),
    )


@router.get("/{file_id}", summary="Get file details")
async def get_file(
    file_id: int,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get file details by ID."""
    service = get_file_service()

    file_record = await service.get_file(file_id, tenant.id)
    if not file_record:
        raise ApplicationException(status_code=404, detail="File not found")

    # Get download URL
    download_url = await service.get_download_url(file_id, tenant.id)

    return create_success_response(
        {
            "id": file_record.id,
            "filename": file_record.filename,
            "content_type": file_record.content_type,
            "size": file_record.file_size,
            "size_human": file_record.human_readable_size,
            "status": file_record.status.value,
            "storage_backend": file_record.storage_backend.value,
            "md5_hash": file_record.md5_hash,
            "sha256_hash": file_record.sha256_hash,
            "download_url": download_url,
            "is_public": file_record.is_public,
            "public_url": file_record.public_url,
            "metadata": file_record.metadata,
            "tags": file_record.tags,
            "created_at": file_record.created_at.isoformat(),
            "updated_at": file_record.updated_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.get("/{file_id}/download", summary="Download file")
async def download_file(
    file_id: int,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Download a file's content."""
    service = get_file_service()

    try:
        content, file_record = await service.download_file(file_id, tenant.id)
    except FileNotFoundError:
        raise ApplicationException(status_code=404, detail="File not found")

    return StreamingResponse(
        io.BytesIO(content),
        media_type=file_record.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{file_record.filename}"',
            "Content-Length": str(file_record.file_size),
        },
    )


@router.get("/{file_id}/url", summary="Get download URL")
async def get_download_url(
    file_id: int,
    expires_in: int = Query(3600, ge=60, le=86400),
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get a presigned download URL for a file."""
    service = get_file_service()

    file_record = await service.get_file(file_id, tenant.id)
    if not file_record:
        raise ApplicationException(status_code=404, detail="File not found")

    url = await service.get_download_url(file_id, tenant.id, expires_in)

    return create_success_response(
        {
            "file_id": file_id,
            "download_url": url,
            "expires_in": expires_in,
        },
        request_id=get_correlation_id(),
    )


@router.put("/{file_id}", summary="Update file metadata")
async def update_file(
    file_id: int,
    data: FileUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Update file metadata."""
    service = get_file_service()

    file_record = await service.get_file(file_id, tenant.id)
    if not file_record:
        raise ApplicationException(status_code=404, detail="File not found")

    if data.metadata is not None:
        file_record.metadata = data.metadata
    if data.tags is not None:
        file_record.tags = data.tags
    if data.is_public is not None:
        file_record.is_public = data.is_public

    await file_record.save()

    return create_success_response(
        {
            "id": file_record.id,
            "filename": file_record.filename,
            "metadata": file_record.metadata,
            "tags": file_record.tags,
            "is_public": file_record.is_public,
            "updated_at": file_record.updated_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.delete("/{file_id}", summary="Delete file")
async def delete_file(
    file_id: int,
    permanent: bool = Query(False, description="Permanently delete from storage"),
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Delete a file."""
    service = get_file_service()

    deleted = await service.delete_file(
        file_id,
        tenant.id,
        soft_delete=not permanent,
    )

    if not deleted:
        raise ApplicationException(status_code=404, detail="File not found")

    return create_success_response(
        {
            "message": "File deleted",
            "permanent": permanent,
        },
        request_id=get_correlation_id(),
    )
