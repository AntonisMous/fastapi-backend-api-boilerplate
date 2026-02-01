# app/features/files/service.py
"""
File service for managing file uploads and downloads.
"""

import io
from datetime import datetime
from typing import BinaryIO, Dict, List, Optional, Any

from app.core.custom_logger import get_logger
from app.features.files.model import FileUpload, FileStatus, StorageBackend as StorageBackendEnum
from app.features.files.storage import StorageBackend, get_storage

logger = get_logger(__name__)

# Allowed content types
ALLOWED_CONTENT_TYPES = {
    # Images
    "image/jpeg", "image/png", "image/gif", "image/webp", "image/svg+xml",
    # Documents
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    # Text
    "text/plain", "text/csv",
    # Archives
    "application/zip", "application/x-tar", "application/gzip",
    # JSON
    "application/json",
}

# Max file size (50MB default)
MAX_FILE_SIZE = 50 * 1024 * 1024


class FileService:
    """Service for file operations."""

    def __init__(
        self,
        storage: Optional[StorageBackend] = None,
        allowed_types: Optional[set] = None,
        max_size: int = MAX_FILE_SIZE,
    ):
        self.storage = storage or get_storage()
        self.allowed_types = allowed_types or ALLOWED_CONTENT_TYPES
        self.max_size = max_size

    async def upload_file(
        self,
        file: BinaryIO,
        filename: str,
        content_type: str,
        tenant_id: Optional[int] = None,
        user_id: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        tags: Optional[List[str]] = None,
        is_public: bool = False,
    ) -> FileUpload:
        """
        Upload a file and create a database record.

        Args:
            file: File-like object
            filename: Original filename
            content_type: MIME type
            tenant_id: Tenant ID for access control
            user_id: User ID who uploaded
            metadata: Custom metadata
            tags: Tags for organization
            is_public: Whether file is publicly accessible

        Returns:
            FileUpload record
        """
        # Validate content type
        if content_type not in self.allowed_types:
            raise ValueError(f"Content type not allowed: {content_type}")

        # Check file size
        file.seek(0, 2)  # Seek to end
        size = file.tell()
        file.seek(0)  # Seek back to start

        if size > self.max_size:
            raise ValueError(f"File too large: {size} bytes (max: {self.max_size})")

        # Generate storage key
        storage_key = StorageBackend.generate_key(
            filename=filename,
            prefix="uploads",
            tenant_id=tenant_id,
        )

        # Create pending record
        file_record = await FileUpload.create(
            filename=filename,
            storage_key=storage_key,
            content_type=content_type,
            file_size=size,
            storage_backend=self._get_backend_type(),
            status=FileStatus.PENDING,
            tenant_id=tenant_id,
            uploaded_by_id=user_id,
            metadata=metadata,
            tags=tags or [],
            is_public=is_public,
        )

        try:
            # Upload to storage
            result = await self.storage.upload(
                file=file,
                key=storage_key,
                content_type=content_type,
                metadata={"filename": filename},
            )

            # Update record with upload details
            file_record.md5_hash = result.get("md5_hash")
            file_record.sha256_hash = result.get("sha256_hash")
            file_record.bucket = result.get("bucket")
            file_record.status = FileStatus.UPLOADED

            # Generate public URL if needed
            if is_public:
                file_record.public_url = await self.storage.get_presigned_url(
                    storage_key,
                    expires_in=86400 * 7,  # 7 days
                )

            await file_record.save()

            logger.info(
                f"File uploaded successfully",
                extra={
                    "file_id": file_record.id,
                    "storage_key": storage_key,
                    "size": size,
                },
            )

            return file_record

        except Exception as e:
            # Mark as error
            file_record.status = FileStatus.ERROR
            file_record.error_message = str(e)
            await file_record.save()

            logger.error(f"File upload failed: {e}")
            raise

    async def get_file(self, file_id: int, tenant_id: Optional[int] = None) -> Optional[FileUpload]:
        """Get a file record by ID."""
        query = FileUpload.filter(id=file_id)
        if tenant_id is not None:
            query = query.filter(tenant_id=tenant_id)

        return await query.first()

    async def get_file_by_key(self, storage_key: str) -> Optional[FileUpload]:
        """Get a file record by storage key."""
        return await FileUpload.get_or_none(storage_key=storage_key)

    async def download_file(self, file_id: int, tenant_id: Optional[int] = None) -> tuple[bytes, FileUpload]:
        """
        Download a file's content.

        Returns:
            Tuple of (file_content, file_record)
        """
        file_record = await self.get_file(file_id, tenant_id)
        if not file_record:
            raise FileNotFoundError(f"File not found: {file_id}")

        if file_record.status == FileStatus.DELETED:
            raise FileNotFoundError(f"File has been deleted: {file_id}")

        content = await self.storage.download(file_record.storage_key)
        return content, file_record

    async def get_download_url(
        self,
        file_id: int,
        tenant_id: Optional[int] = None,
        expires_in: int = 3600,
    ) -> str:
        """Get a presigned download URL."""
        file_record = await self.get_file(file_id, tenant_id)
        if not file_record:
            raise FileNotFoundError(f"File not found: {file_id}")

        return await self.storage.get_presigned_url(
            file_record.storage_key,
            expires_in=expires_in,
        )

    async def get_upload_url(
        self,
        filename: str,
        content_type: str,
        tenant_id: Optional[int] = None,
        expires_in: int = 3600,
    ) -> Dict[str, str]:
        """
        Get a presigned URL for direct upload.

        Returns:
            Dict with upload_url and storage_key
        """
        storage_key = StorageBackend.generate_key(
            filename=filename,
            prefix="uploads",
            tenant_id=tenant_id,
        )

        upload_url = await self.storage.get_presigned_url(
            storage_key,
            expires_in=expires_in,
            for_upload=True,
        )

        return {
            "upload_url": upload_url,
            "storage_key": storage_key,
            "expires_in": expires_in,
        }

    async def delete_file(
        self,
        file_id: int,
        tenant_id: Optional[int] = None,
        soft_delete: bool = True,
    ) -> bool:
        """
        Delete a file.

        Args:
            file_id: File ID
            tenant_id: Tenant ID for access control
            soft_delete: If True, only mark as deleted; if False, also delete from storage
        """
        file_record = await self.get_file(file_id, tenant_id)
        if not file_record:
            return False

        if soft_delete:
            file_record.status = FileStatus.DELETED
            file_record.deleted_at = datetime.utcnow()
            await file_record.save()
        else:
            # Delete from storage
            await self.storage.delete(file_record.storage_key)
            if file_record.thumbnail_key:
                await self.storage.delete(file_record.thumbnail_key)
            await file_record.delete()

        logger.info(f"File deleted: {file_id} (soft={soft_delete})")
        return True

    async def list_files(
        self,
        tenant_id: Optional[int] = None,
        user_id: Optional[int] = None,
        status: Optional[FileStatus] = None,
        content_type: Optional[str] = None,
        tags: Optional[List[str]] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[FileUpload]:
        """List files with filters."""
        query = FileUpload.all()

        if tenant_id is not None:
            query = query.filter(tenant_id=tenant_id)
        if user_id is not None:
            query = query.filter(uploaded_by_id=user_id)
        if status is not None:
            query = query.filter(status=status)
        if content_type is not None:
            query = query.filter(content_type__startswith=content_type)

        # Exclude deleted files by default
        if status != FileStatus.DELETED:
            query = query.exclude(status=FileStatus.DELETED)

        return await query.order_by("-created_at").offset(offset).limit(limit)

    def _get_backend_type(self) -> StorageBackendEnum:
        """Get the storage backend type enum."""
        from app.features.files.storage import (
            LocalStorageBackend,
            S3StorageBackend,
            GCSStorageBackend,
        )

        if isinstance(self.storage, LocalStorageBackend):
            return StorageBackendEnum.LOCAL
        elif isinstance(self.storage, S3StorageBackend):
            return StorageBackendEnum.S3
        elif isinstance(self.storage, GCSStorageBackend):
            return StorageBackendEnum.GCS
        else:
            return StorageBackendEnum.LOCAL


# Global service instance
_file_service: Optional[FileService] = None


def get_file_service() -> FileService:
    """Get or create the file service singleton."""
    global _file_service

    if _file_service is None:
        _file_service = FileService()

    return _file_service
