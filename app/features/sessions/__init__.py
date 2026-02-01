# app/features/sessions/__init__.py
"""
Session Management feature.

Tracks active user sessions with device info and provides remote logout capability.
"""

from app.features.sessions.model import UserSession
from app.features.sessions.service import SessionService

__all__ = [
    "UserSession",
    "SessionService",
]
