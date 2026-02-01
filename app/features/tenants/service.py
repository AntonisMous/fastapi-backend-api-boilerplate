# app/features/tenants/service.py

import re
from typing import Optional

from app.features.tenants.model import Tenant


def generate_slug(name: str) -> str:
    """Generate a URL-safe slug from a tenant name."""
    slug = name.lower()
    slug = re.sub(r'[^a-z0-9]+', '-', slug)
    slug = slug.strip('-')
    return slug


class TenantService:
    @staticmethod
    async def create_tenant(name: str) -> Tenant:
        """Create a new tenant with auto-generated slug."""
        base_slug = generate_slug(name)
        slug = base_slug

        # Ensure unique slug by appending number if needed
        counter = 1
        while await Tenant.exists(slug=slug):
            slug = f"{base_slug}-{counter}"
            counter += 1

        tenant = await Tenant.create(
            name=name,
            slug=slug,
            is_active=True,
        )
        return tenant

    @staticmethod
    async def get_tenant_by_id(tenant_id: int) -> Optional[Tenant]:
        """Get a tenant by ID."""
        return await Tenant.get_or_none(id=tenant_id)

    @staticmethod
    async def get_tenant_by_slug(slug: str) -> Optional[Tenant]:
        """Get a tenant by slug."""
        return await Tenant.get_or_none(slug=slug)
