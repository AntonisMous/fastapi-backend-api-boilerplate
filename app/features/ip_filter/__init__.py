# app/features/ip_filter/__init__.py
"""
IP Allow/Block List feature.

Provides IP-based access control with allowlists, blocklists, and per-tenant rules.
"""

from app.features.ip_filter.model import IPRule, IPRuleType
from app.features.ip_filter.service import IPFilterService

__all__ = [
    "IPRule",
    "IPRuleType",
    "IPFilterService",
]
