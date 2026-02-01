# app/features/batch/__init__.py
"""
Batch Operations feature.

Provides bulk create/update/delete operations with transaction support.
"""

from app.features.batch.service import BatchService, BatchResult

__all__ = [
    "BatchService",
    "BatchResult",
]
