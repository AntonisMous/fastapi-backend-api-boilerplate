# app/features/ip_filter/service.py
"""
IP filtering service.
"""

import ipaddress
import logging
from datetime import datetime, timezone
from typing import Optional

from app.core.cache import cache
from app.features.ip_filter.model import IPRule, IPRuleType

logger = logging.getLogger(__name__)

# Cache TTL for IP rules
RULES_CACHE_TTL = 300  # 5 minutes


class IPFilterService:
    """
    Service for IP-based access control.

    Supports:
    - Individual IP addresses (IPv4 and IPv6)
    - CIDR ranges
    - Global and tenant-specific rules
    - Allowlists and blocklists
    - Rule expiration
    """

    @staticmethod
    def _parse_ip(ip_str: str) -> Optional[ipaddress.IPv4Address | ipaddress.IPv6Address]:
        """Parse an IP address string."""
        try:
            return ipaddress.ip_address(ip_str)
        except ValueError:
            return None

    @staticmethod
    def _parse_network(network_str: str) -> Optional[ipaddress.IPv4Network | ipaddress.IPv6Network]:
        """Parse a network/CIDR string."""
        try:
            return ipaddress.ip_network(network_str, strict=False)
        except ValueError:
            return None

    @staticmethod
    def _ip_in_network(
        ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
        network: ipaddress.IPv4Network | ipaddress.IPv6Network,
    ) -> bool:
        """Check if an IP is in a network."""
        try:
            return ip in network
        except TypeError:
            # IPv4/IPv6 mismatch
            return False

    @staticmethod
    async def _get_rules(
        tenant_id: Optional[int] = None,
        rule_type: Optional[IPRuleType] = None,
    ) -> list[IPRule]:
        """
        Get active IP rules.

        Args:
            tenant_id: Optional tenant ID (also includes global rules)
            rule_type: Optional filter by rule type

        Returns:
            List of active rules
        """
        # Build cache key
        cache_key = f"ip_rules:{tenant_id or 'global'}:{rule_type.value if rule_type else 'all'}"

        # Try cache first
        cached = await cache.get(cache_key)
        if cached is not None:
            return cached

        # Query rules
        query = IPRule.filter(is_active=True)

        # Include global rules and tenant-specific rules
        if tenant_id:
            query = query.filter(tenant_id__in=[None, tenant_id])
        else:
            query = query.filter(tenant_id=None)

        if rule_type:
            query = query.filter(rule_type=rule_type)

        # Exclude expired rules
        now = datetime.now(timezone.utc)
        query = query.filter(
            expires_at__isnull=True
        ) | query.filter(
            expires_at__gt=now
        )

        rules = await query.all()

        # Cache the results
        await cache.set(cache_key, rules, ttl=RULES_CACHE_TTL)

        return rules

    @staticmethod
    async def check_ip(
        ip_address: str,
        tenant_id: Optional[int] = None,
    ) -> tuple[bool, Optional[str]]:
        """
        Check if an IP address is allowed.

        Logic:
        1. If IP matches any BLOCK rule -> blocked
        2. If there are ALLOW rules and IP doesn't match any -> blocked
        3. Otherwise -> allowed

        Args:
            ip_address: IP address to check
            tenant_id: Optional tenant ID for tenant-specific rules

        Returns:
            Tuple of (is_allowed, reason)
        """
        ip = IPFilterService._parse_ip(ip_address)
        if ip is None:
            logger.warning(f"Invalid IP address: {ip_address}")
            return False, "Invalid IP address"

        # Get all rules for this scope
        allow_rules = await IPFilterService._get_rules(tenant_id, IPRuleType.ALLOW)
        block_rules = await IPFilterService._get_rules(tenant_id, IPRuleType.BLOCK)

        # Check block rules first
        for rule in block_rules:
            if rule.cidr:
                network = IPFilterService._parse_network(f"{rule.ip_address}/{rule.cidr}")
                if network and IPFilterService._ip_in_network(ip, network):
                    logger.info(f"IP {ip_address} blocked by rule: {rule}")
                    return False, f"IP blocked: {rule.description or rule.cidr_notation}"
            else:
                if str(ip) == rule.ip_address:
                    logger.info(f"IP {ip_address} blocked by rule: {rule}")
                    return False, f"IP blocked: {rule.description or rule.ip_address}"

        # If there are allow rules, IP must match at least one
        if allow_rules:
            for rule in allow_rules:
                if rule.cidr:
                    network = IPFilterService._parse_network(f"{rule.ip_address}/{rule.cidr}")
                    if network and IPFilterService._ip_in_network(ip, network):
                        return True, None
                else:
                    if str(ip) == rule.ip_address:
                        return True, None

            # No allow rule matched
            logger.info(f"IP {ip_address} not in allowlist")
            return False, "IP not in allowlist"

        # No allow rules = allow by default (unless blocked)
        return True, None

    @staticmethod
    async def add_rule(
        rule_type: IPRuleType,
        ip_address: str,
        cidr: Optional[int] = None,
        tenant_id: Optional[int] = None,
        description: Optional[str] = None,
        created_by_id: Optional[int] = None,
        expires_at: Optional[datetime] = None,
    ) -> IPRule:
        """
        Add a new IP rule.

        Args:
            rule_type: ALLOW or BLOCK
            ip_address: IP address or network address
            cidr: CIDR prefix length (e.g., 24 for /24)
            tenant_id: Optional tenant scope
            description: Optional description
            created_by_id: User who created the rule
            expires_at: Optional expiration datetime

        Returns:
            Created rule
        """
        # Validate IP/CIDR
        if cidr:
            network = IPFilterService._parse_network(f"{ip_address}/{cidr}")
            if network is None:
                raise ValueError(f"Invalid CIDR: {ip_address}/{cidr}")
            # Normalize to network address
            ip_address = str(network.network_address)
        else:
            ip = IPFilterService._parse_ip(ip_address)
            if ip is None:
                raise ValueError(f"Invalid IP address: {ip_address}")
            ip_address = str(ip)

        rule = await IPRule.create(
            rule_type=rule_type,
            ip_address=ip_address,
            cidr=cidr,
            tenant_id=tenant_id,
            description=description,
            created_by_id=created_by_id,
            expires_at=expires_at,
        )

        # Invalidate cache
        await IPFilterService._invalidate_cache(tenant_id)

        logger.info(f"Created IP rule: {rule}")
        return rule

    @staticmethod
    async def remove_rule(rule_id: int, tenant_id: Optional[int] = None) -> bool:
        """
        Remove an IP rule.

        Args:
            rule_id: Rule ID to remove
            tenant_id: Optional tenant scope for validation

        Returns:
            True if rule was removed
        """
        query = IPRule.filter(id=rule_id)
        if tenant_id:
            query = query.filter(tenant_id=tenant_id)

        deleted = await query.delete()

        if deleted:
            await IPFilterService._invalidate_cache(tenant_id)
            logger.info(f"Deleted IP rule: {rule_id}")

        return deleted > 0

    @staticmethod
    async def list_rules(
        tenant_id: Optional[int] = None,
        rule_type: Optional[IPRuleType] = None,
        include_expired: bool = False,
    ) -> list[dict]:
        """
        List IP rules.

        Args:
            tenant_id: Optional tenant filter
            rule_type: Optional rule type filter
            include_expired: Whether to include expired rules

        Returns:
            List of rule dictionaries
        """
        query = IPRule.filter()

        if tenant_id:
            query = query.filter(tenant_id__in=[None, tenant_id])
        else:
            query = query.filter(tenant_id=None)

        if rule_type:
            query = query.filter(rule_type=rule_type)

        if not include_expired:
            now = datetime.now(timezone.utc)
            query = query.filter(
                expires_at__isnull=True
            ) | query.filter(
                expires_at__gt=now
            )

        rules = await query.order_by("-created_at").all()

        return [
            {
                "id": rule.id,
                "rule_type": rule.rule_type.value,
                "ip_address": rule.ip_address,
                "cidr": rule.cidr,
                "cidr_notation": rule.cidr_notation,
                "tenant_id": rule.tenant_id,
                "description": rule.description,
                "is_active": rule.is_active,
                "expires_at": rule.expires_at.isoformat() if rule.expires_at else None,
                "created_at": rule.created_at.isoformat(),
            }
            for rule in rules
        ]

    @staticmethod
    async def _invalidate_cache(tenant_id: Optional[int] = None) -> None:
        """Invalidate IP rules cache."""
        patterns = [
            f"ip_rules:{tenant_id or 'global'}:*",
            "ip_rules:global:*",  # Always invalidate global cache
        ]
        for pattern in patterns:
            await cache.delete_pattern(pattern)
