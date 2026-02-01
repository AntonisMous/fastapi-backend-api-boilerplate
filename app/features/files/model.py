# app/features/files/model.py
"""
File metadata model for tracking uploaded files.
"""

from enum import Enum
from typing import Optional

from tortoise import fields
from tortoise.models import Model


class FileStatus(str, Enum):
    """File status values."""
    PENDING = "pending"  # Upload initiated but not complete
    UPLOADED = "uploaded"  # Successfully uploaded
    PROCESSING = "processing"  # Being processed (e.g., thumbnail generation)
    READY = "ready"  # Fully processed and ready to use
    ERROR = "error"  # Upload or processing failed
    DELETED = "deleted"  # Soft deleted


class StorageBackend(str, Enum):
    """Storage backend types."""
    LOCAL = "local"
    S3 = "s3"
    GCS = "gcs"


class FileUpload(Model):
    """
    Model for tracking uploaded files.

    Stores metadata about uploaded files including:
    - Original filename and content type
    - Storage location (backend and path)
    - File size and checksums
    - Thumbnail information (if applicable)
    - Access control (tenant, user)
    """
    id = fields.IntField(pk=True)

    # File identification
    filename = fields.CharField(max_length=255)  # Original filename
    storage_key = fields.CharField(max_length=500, unique=True, index=True)  # Storage path/key
    content_type = fields.CharField(max_length=100)
    file_size = fields.BigIntField()  # Size in bytes

    # Storage info
    storage_backend = fields.CharEnumField(StorageBackend, default=StorageBackend.LOCAL)
    bucket = fields.CharField(max_length=255, null=True)  # S3 bucket or GCS bucket

    # Checksums for integrity
    md5_hash = fields.CharField(max_length=32, null=True, index=True)
    sha256_hash = fields.CharField(max_length=64, null=True)

    # Status
    status = fields.CharEnumField(FileStatus, default=FileStatus.PENDING, index=True)
    error_message = fields.TextField(null=True)

    # Thumbnail (for images)
    has_thumbnail = fields.BooleanField(default=False)
    thumbnail_key = fields.CharField(max_length=500, null=True)

    # Access control
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="files",
        null=True,
        on_delete=fields.SET_NULL,
    )
    uploaded_by = fields.ForeignKeyField(
        "models.User",
        related_name="uploaded_files",
        null=True,
        on_delete=fields.SET_NULL,
    )

    # Public access
    is_public = fields.BooleanField(default=False)
    public_url = fields.CharField(max_length=2048, null=True)

    # Metadata
    metadata = fields.JSONField(null=True)  # Custom metadata
    tags = fields.JSONField(default=list)  # Tags for organization

    # Timestamps
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    deleted_at = fields.DatetimeField(null=True)

    class Meta:
        table = "file_uploads"

    def __str__(self):
        return f"FileUpload({self.filename}: {self.storage_key})"

    @property
    def extension(self) -> str:
        """Get file extension."""
        if "." in self.filename:
            return self.filename.rsplit(".", 1)[1].lower()
        return ""

    @property
    def is_image(self) -> bool:
        """Check if file is an image."""
        return self.content_type.startswith("image/")

    @property
    def human_readable_size(self) -> str:
        """Get human-readable file size."""
        size = self.file_size
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if size < 1024:
                return f"{size:.2f} {unit}"
            size /= 1024
        return f"{size:.2f} PB"
