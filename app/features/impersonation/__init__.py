# app/features/impersonation/__init__.py
"""
User Impersonation feature.

Allows admin users to act as another user for support purposes.
All actions are audited.
"""

from app.features.impersonation.model import ImpersonationLog
from app.features.impersonation.service import ImpersonationService

__all__ = [
    "ImpersonationLog",
    "ImpersonationService",
]
