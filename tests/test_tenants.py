# tests/test_tenants.py
"""
Tests for tenant functionality.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_register_with_tenant(client: AsyncClient):
    """Test user registration creates a tenant."""
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "tenant_test@example.com",
            "password": "SecureP@ss123",
            "tenant_name": "My Test Company",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "access_token" in data["data"]


@pytest.mark.asyncio
async def test_register_without_tenant(client: AsyncClient):
    """Test user registration without tenant."""
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "no_tenant@example.com",
            "password": "SecureP@ss123",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True


@pytest.mark.asyncio
async def test_tenant_slug_generation(client: AsyncClient):
    """Test that tenants get unique slugs."""
    from app.features.tenants.model import Tenant

    # Register first user with tenant
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "slug_test1@example.com",
            "password": "SecureP@ss123",
            "tenant_name": "Test Company",
        },
    )

    # Register second user with same tenant name
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "slug_test2@example.com",
            "password": "SecureP@ss123",
            "tenant_name": "Test Company",
        },
    )

    # Verify slugs are unique
    tenants = await Tenant.filter(name="Test Company").all()
    assert len(tenants) == 2
    slugs = [t.slug for t in tenants]
    assert len(set(slugs)) == 2  # All slugs should be unique
