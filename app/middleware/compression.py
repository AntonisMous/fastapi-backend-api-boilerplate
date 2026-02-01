# app/middleware/compression.py
"""
Response compression middleware.

Compresses response bodies using gzip or brotli based on
client Accept-Encoding header.
"""

import gzip
import io
from typing import Callable, List, Set

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

from app.core.custom_logger import get_logger

logger = get_logger(__name__)

# Content types that benefit from compression
COMPRESSIBLE_TYPES: Set[str] = {
    "text/html",
    "text/css",
    "text/plain",
    "text/xml",
    "text/javascript",
    "application/json",
    "application/javascript",
    "application/xml",
    "application/xhtml+xml",
    "application/rss+xml",
    "application/atom+xml",
    "application/x-javascript",
    "image/svg+xml",
}


class CompressionMiddleware(BaseHTTPMiddleware):
    """
    Middleware to compress HTTP responses.

    Supports gzip compression (brotli can be added with brotli package).
    Only compresses responses larger than minimum_size bytes.
    """

    def __init__(
        self,
        app: ASGIApp,
        minimum_size: int = 500,
        compression_level: int = 6,
        exclude_paths: List[str] = None,
        exclude_content_types: List[str] = None,
    ):
        """
        Initialize compression middleware.

        Args:
            app: ASGI application
            minimum_size: Minimum response size to compress (bytes)
            compression_level: Gzip compression level (1-9)
            exclude_paths: Paths to exclude from compression
            exclude_content_types: Content types to exclude
        """
        super().__init__(app)
        self.minimum_size = minimum_size
        self.compression_level = compression_level
        self.exclude_paths = exclude_paths or []
        self.exclude_content_types = set(exclude_content_types or [])

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Check if client accepts compression
        accept_encoding = request.headers.get("Accept-Encoding", "")

        if "gzip" not in accept_encoding:
            return await call_next(request)

        # Skip excluded paths
        if any(request.url.path.startswith(path) for path in self.exclude_paths):
            return await call_next(request)

        # Process request
        response = await call_next(request)

        # Check if response should be compressed
        content_type = response.headers.get("Content-Type", "")

        # Skip if content type is excluded
        if content_type in self.exclude_content_types:
            return response

        # Skip if not a compressible content type
        base_content_type = content_type.split(";")[0].strip()
        if base_content_type not in COMPRESSIBLE_TYPES:
            return response

        # Skip if already compressed
        if "Content-Encoding" in response.headers:
            return response

        # Read response body
        body = b""
        async for chunk in response.body_iterator:
            body += chunk

        # Skip if too small
        if len(body) < self.minimum_size:
            return Response(
                content=body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        # Compress body
        compressed_body = self._gzip_compress(body)

        # Only use compressed if it's actually smaller
        if len(compressed_body) >= len(body):
            return Response(
                content=body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        # Create new response with compressed body
        headers = dict(response.headers)
        headers["Content-Encoding"] = "gzip"
        headers["Content-Length"] = str(len(compressed_body))
        headers["Vary"] = "Accept-Encoding"

        return Response(
            content=compressed_body,
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )

    def _gzip_compress(self, data: bytes) -> bytes:
        """Compress data using gzip."""
        buf = io.BytesIO()
        with gzip.GzipFile(
            fileobj=buf,
            mode="wb",
            compresslevel=self.compression_level,
        ) as f:
            f.write(data)
        return buf.getvalue()


class BrotliCompressionMiddleware(BaseHTTPMiddleware):
    """
    Middleware for Brotli compression (requires brotli package).

    Brotli provides better compression ratios than gzip for text.
    """

    def __init__(
        self,
        app: ASGIApp,
        minimum_size: int = 500,
        quality: int = 4,
        exclude_paths: List[str] = None,
    ):
        super().__init__(app)
        self.minimum_size = minimum_size
        self.quality = quality
        self.exclude_paths = exclude_paths or []
        self._brotli_available = self._check_brotli()

    def _check_brotli(self) -> bool:
        """Check if brotli module is available."""
        try:
            import brotli
            return True
        except ImportError:
            logger.warning("Brotli compression requested but brotli package not installed")
            return False

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        if not self._brotli_available:
            return await call_next(request)

        accept_encoding = request.headers.get("Accept-Encoding", "")

        if "br" not in accept_encoding:
            return await call_next(request)

        if any(request.url.path.startswith(path) for path in self.exclude_paths):
            return await call_next(request)

        response = await call_next(request)

        content_type = response.headers.get("Content-Type", "")
        base_content_type = content_type.split(";")[0].strip()

        if base_content_type not in COMPRESSIBLE_TYPES:
            return response

        if "Content-Encoding" in response.headers:
            return response

        body = b""
        async for chunk in response.body_iterator:
            body += chunk

        if len(body) < self.minimum_size:
            return Response(
                content=body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        import brotli
        compressed_body = brotli.compress(body, quality=self.quality)

        if len(compressed_body) >= len(body):
            return Response(
                content=body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        headers = dict(response.headers)
        headers["Content-Encoding"] = "br"
        headers["Content-Length"] = str(len(compressed_body))
        headers["Vary"] = "Accept-Encoding"

        return Response(
            content=compressed_body,
            status_code=response.status_code,
            headers=headers,
            media_type=response.media_type,
        )
