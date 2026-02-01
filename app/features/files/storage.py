# app/features/files/storage.py
"""
Storage backend abstraction for file uploads.

Provides a unified interface for:
- Local filesystem storage
- AWS S3 storage
- Google Cloud Storage
"""

import hashlib
import os
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO, Dict, Optional, Tuple

from app.core.custom_logger import get_logger
from app.core.settings_factory import get_settings

logger = get_logger(__name__)


class StorageBackend(ABC):
    """Abstract base class for storage backends."""

    @abstractmethod
    async def upload(
        self,
        file: BinaryIO,
        key: str,
        content_type: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Upload a file to storage.

        Args:
            file: File-like object to upload
            key: Storage key/path
            content_type: MIME type
            metadata: Optional metadata

        Returns:
            Dict with upload details (size, checksums, etc.)
        """
        pass

    @abstractmethod
    async def download(self, key: str) -> bytes:
        """Download a file from storage."""
        pass

    @abstractmethod
    async def delete(self, key: str) -> bool:
        """Delete a file from storage."""
        pass

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Check if a file exists."""
        pass

    @abstractmethod
    async def get_presigned_url(
        self,
        key: str,
        expires_in: int = 3600,
        for_upload: bool = False,
    ) -> str:
        """
        Get a presigned URL for direct access.

        Args:
            key: Storage key
            expires_in: URL expiration in seconds
            for_upload: If True, generate upload URL

        Returns:
            Presigned URL
        """
        pass

    @staticmethod
    def generate_key(
        filename: str,
        prefix: str = "",
        tenant_id: Optional[int] = None,
    ) -> str:
        """
        Generate a unique storage key for a file.

        Format: {prefix}/{tenant_id}/{date}/{uuid}/{filename}
        """
        unique_id = str(uuid.uuid4())
        date_str = datetime.utcnow().strftime("%Y/%m/%d")

        parts = []
        if prefix:
            parts.append(prefix)
        if tenant_id:
            parts.append(f"tenant_{tenant_id}")
        parts.append(date_str)
        parts.append(unique_id)
        parts.append(filename)

        return "/".join(parts)

    @staticmethod
    def calculate_checksums(data: bytes) -> Tuple[str, str]:
        """Calculate MD5 and SHA256 checksums."""
        md5 = hashlib.md5(data).hexdigest()
        sha256 = hashlib.sha256(data).hexdigest()
        return md5, sha256


class LocalStorageBackend(StorageBackend):
    """Local filesystem storage backend."""

    def __init__(self, base_path: str = "./uploads"):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _get_full_path(self, key: str) -> Path:
        """Get full filesystem path for a key."""
        return self.base_path / key

    async def upload(
        self,
        file: BinaryIO,
        key: str,
        content_type: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Upload file to local storage."""
        full_path = self._get_full_path(key)
        full_path.parent.mkdir(parents=True, exist_ok=True)

        # Read file content
        content = file.read()
        size = len(content)
        md5, sha256 = self.calculate_checksums(content)

        # Write to disk
        with open(full_path, "wb") as f:
            f.write(content)

        logger.info(f"Uploaded file to local storage: {key}")

        return {
            "size": size,
            "md5_hash": md5,
            "sha256_hash": sha256,
            "storage_key": key,
        }

    async def download(self, key: str) -> bytes:
        """Download file from local storage."""
        full_path = self._get_full_path(key)

        if not full_path.exists():
            raise FileNotFoundError(f"File not found: {key}")

        with open(full_path, "rb") as f:
            return f.read()

    async def delete(self, key: str) -> bool:
        """Delete file from local storage."""
        full_path = self._get_full_path(key)

        if full_path.exists():
            full_path.unlink()
            logger.info(f"Deleted file from local storage: {key}")
            return True

        return False

    async def exists(self, key: str) -> bool:
        """Check if file exists in local storage."""
        return self._get_full_path(key).exists()

    async def get_presigned_url(
        self,
        key: str,
        expires_in: int = 3600,
        for_upload: bool = False,
    ) -> str:
        """
        Get URL for local file access.

        For local storage, this returns a relative path that should be
        served by the application or a web server.
        """
        # In production, you'd serve this through nginx or similar
        return f"/files/{key}"


class S3StorageBackend(StorageBackend):
    """AWS S3 storage backend."""

    def __init__(
        self,
        bucket: str,
        region: str = "us-east-1",
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        endpoint_url: Optional[str] = None,
    ):
        self.bucket = bucket
        self.region = region
        self.endpoint_url = endpoint_url
        self._client = None
        self._access_key = access_key
        self._secret_key = secret_key

    async def _get_client(self):
        """Get or create S3 client."""
        if self._client is None:
            import aioboto3

            session = aioboto3.Session()
            self._client = await session.client(
                "s3",
                region_name=self.region,
                aws_access_key_id=self._access_key,
                aws_secret_access_key=self._secret_key,
                endpoint_url=self.endpoint_url,
            ).__aenter__()

        return self._client

    async def upload(
        self,
        file: BinaryIO,
        key: str,
        content_type: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Upload file to S3."""
        client = await self._get_client()

        content = file.read()
        size = len(content)
        md5, sha256 = self.calculate_checksums(content)

        extra_args = {
            "ContentType": content_type,
        }
        if metadata:
            extra_args["Metadata"] = metadata

        await client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=content,
            **extra_args,
        )

        logger.info(f"Uploaded file to S3: {self.bucket}/{key}")

        return {
            "size": size,
            "md5_hash": md5,
            "sha256_hash": sha256,
            "storage_key": key,
            "bucket": self.bucket,
        }

    async def download(self, key: str) -> bytes:
        """Download file from S3."""
        client = await self._get_client()

        response = await client.get_object(Bucket=self.bucket, Key=key)
        content = await response["Body"].read()

        return content

    async def delete(self, key: str) -> bool:
        """Delete file from S3."""
        client = await self._get_client()

        await client.delete_object(Bucket=self.bucket, Key=key)
        logger.info(f"Deleted file from S3: {self.bucket}/{key}")

        return True

    async def exists(self, key: str) -> bool:
        """Check if file exists in S3."""
        client = await self._get_client()

        try:
            await client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    async def get_presigned_url(
        self,
        key: str,
        expires_in: int = 3600,
        for_upload: bool = False,
    ) -> str:
        """Get presigned URL for S3 object."""
        client = await self._get_client()

        method = "put_object" if for_upload else "get_object"

        url = await client.generate_presigned_url(
            method,
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )

        return url


class GCSStorageBackend(StorageBackend):
    """Google Cloud Storage backend."""

    def __init__(
        self,
        bucket: str,
        credentials_path: Optional[str] = None,
    ):
        self.bucket_name = bucket
        self.credentials_path = credentials_path
        self._client = None
        self._bucket = None

    async def _get_bucket(self):
        """Get or create GCS bucket reference."""
        if self._bucket is None:
            from google.cloud import storage

            if self.credentials_path:
                self._client = storage.Client.from_service_account_json(
                    self.credentials_path
                )
            else:
                self._client = storage.Client()

            self._bucket = self._client.bucket(self.bucket_name)

        return self._bucket

    async def upload(
        self,
        file: BinaryIO,
        key: str,
        content_type: str,
        metadata: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Upload file to GCS."""
        bucket = await self._get_bucket()

        content = file.read()
        size = len(content)
        md5, sha256 = self.calculate_checksums(content)

        blob = bucket.blob(key)
        blob.upload_from_string(content, content_type=content_type)

        if metadata:
            blob.metadata = metadata
            blob.patch()

        logger.info(f"Uploaded file to GCS: {self.bucket_name}/{key}")

        return {
            "size": size,
            "md5_hash": md5,
            "sha256_hash": sha256,
            "storage_key": key,
            "bucket": self.bucket_name,
        }

    async def download(self, key: str) -> bytes:
        """Download file from GCS."""
        bucket = await self._get_bucket()
        blob = bucket.blob(key)

        return blob.download_as_bytes()

    async def delete(self, key: str) -> bool:
        """Delete file from GCS."""
        bucket = await self._get_bucket()
        blob = bucket.blob(key)

        blob.delete()
        logger.info(f"Deleted file from GCS: {self.bucket_name}/{key}")

        return True

    async def exists(self, key: str) -> bool:
        """Check if file exists in GCS."""
        bucket = await self._get_bucket()
        blob = bucket.blob(key)

        return blob.exists()

    async def get_presigned_url(
        self,
        key: str,
        expires_in: int = 3600,
        for_upload: bool = False,
    ) -> str:
        """Get signed URL for GCS object."""
        bucket = await self._get_bucket()
        blob = bucket.blob(key)

        method = "PUT" if for_upload else "GET"

        url = blob.generate_signed_url(
            version="v4",
            expiration=timedelta(seconds=expires_in),
            method=method,
        )

        return url


# Factory function
def create_storage_backend(
    backend_type: str = "local",
    **kwargs,
) -> StorageBackend:
    """
    Create a storage backend instance.

    Args:
        backend_type: "local", "s3", or "gcs"
        **kwargs: Backend-specific configuration

    Returns:
        StorageBackend instance
    """
    settings = get_settings()

    if backend_type == "local":
        base_path = kwargs.get("base_path", "./uploads")
        return LocalStorageBackend(base_path=base_path)

    elif backend_type == "s3":
        return S3StorageBackend(
            bucket=kwargs.get("bucket", getattr(settings, "s3_bucket", "")),
            region=kwargs.get("region", getattr(settings, "s3_region", "us-east-1")),
            access_key=kwargs.get("access_key", getattr(settings, "aws_access_key_id", None)),
            secret_key=kwargs.get("secret_key", getattr(settings, "aws_secret_access_key", None)),
            endpoint_url=kwargs.get("endpoint_url", getattr(settings, "s3_endpoint_url", None)),
        )

    elif backend_type == "gcs":
        return GCSStorageBackend(
            bucket=kwargs.get("bucket", getattr(settings, "gcs_bucket", "")),
            credentials_path=kwargs.get(
                "credentials_path",
                getattr(settings, "gcs_credentials_path", None),
            ),
        )

    else:
        raise ValueError(f"Unknown storage backend: {backend_type}")


# Global storage instance
_storage: Optional[StorageBackend] = None


def get_storage() -> StorageBackend:
    """Get or create the default storage backend."""
    global _storage

    if _storage is None:
        settings = get_settings()
        backend_type = getattr(settings, "storage_backend", "local")
        _storage = create_storage_backend(backend_type)

    return _storage
