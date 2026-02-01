# tests/test_items.py
"""
Tests for items CRUD endpoints with tenant isolation.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_item_success(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test successful item creation."""
    client, _ = tenant_authenticated_client

    response = await client.post(
        "/api/v1/items/",
        json={"name": "Test Item", "description": "A test item"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["success"] is True
    assert data["data"]["name"] == "Test Item"
    assert data["data"]["description"] == "A test item"
    assert data["data"]["status"] == "active"


@pytest.mark.asyncio
async def test_create_item_without_description(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test item creation without description."""
    client, _ = tenant_authenticated_client

    response = await client.post(
        "/api/v1/items/",
        json={"name": "Item Without Description"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["data"]["name"] == "Item Without Description"
    assert data["data"]["description"] is None


@pytest.mark.asyncio
async def test_create_item_without_tenant_fails(authenticated_client: tuple[AsyncClient, dict]):
    """Test that item creation fails for user without tenant."""
    client, _ = authenticated_client

    response = await client.post(
        "/api/v1/items/",
        json={"name": "Test Item"},
    )

    assert response.status_code == 403
    assert "not associated with a tenant" in response.json()["detail"]


@pytest.mark.asyncio
async def test_list_items_empty(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test listing items when none exist."""
    client, _ = tenant_authenticated_client

    response = await client.get("/api/v1/items/")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"] == []


@pytest.mark.asyncio
async def test_list_items_with_pagination(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test listing items with pagination."""
    client, _ = tenant_authenticated_client

    # Create multiple items
    for i in range(5):
        await client.post(
            "/api/v1/items/",
            json={"name": f"Item {i}"},
        )

    # Get first page
    response = await client.get("/api/v1/items/?page=1&page_size=2")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert len(data["data"]) == 2
    assert data["meta"]["pagination"]["total"] == 5
    assert data["meta"]["pagination"]["page"] == 1
    assert data["meta"]["pagination"]["pages"] == 3


@pytest.mark.asyncio
async def test_get_item_success(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test getting an item by ID."""
    client, _ = tenant_authenticated_client

    # Create an item
    create_response = await client.post(
        "/api/v1/items/",
        json={"name": "Get Test Item", "description": "Test description"},
    )
    item_id = create_response.json()["data"]["id"]

    # Get the item
    response = await client.get(f"/api/v1/items/{item_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["id"] == item_id
    assert data["data"]["name"] == "Get Test Item"


@pytest.mark.asyncio
async def test_get_item_not_found(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test getting a non-existent item."""
    client, _ = tenant_authenticated_client

    response = await client.get("/api/v1/items/99999")

    assert response.status_code == 404
    assert "not found" in response.json()["detail"]


@pytest.mark.asyncio
async def test_update_item_success(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test updating an item."""
    client, _ = tenant_authenticated_client

    # Create an item
    create_response = await client.post(
        "/api/v1/items/",
        json={"name": "Original Name"},
    )
    item_id = create_response.json()["data"]["id"]

    # Update the item
    response = await client.put(
        f"/api/v1/items/{item_id}",
        json={"name": "Updated Name", "description": "New description"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["name"] == "Updated Name"
    assert data["data"]["description"] == "New description"


@pytest.mark.asyncio
async def test_update_item_status(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test updating item status."""
    client, _ = tenant_authenticated_client

    # Create an item
    create_response = await client.post(
        "/api/v1/items/",
        json={"name": "Status Test"},
    )
    item_id = create_response.json()["data"]["id"]

    # Archive the item
    response = await client.put(
        f"/api/v1/items/{item_id}",
        json={"status": "archived"},
    )

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "archived"


@pytest.mark.asyncio
async def test_update_item_invalid_status(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test updating item with invalid status fails."""
    client, _ = tenant_authenticated_client

    # Create an item
    create_response = await client.post(
        "/api/v1/items/",
        json={"name": "Invalid Status Test"},
    )
    item_id = create_response.json()["data"]["id"]

    # Try invalid status
    response = await client.put(
        f"/api/v1/items/{item_id}",
        json={"status": "invalid"},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_delete_item_success(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test deleting an item."""
    client, _ = tenant_authenticated_client

    # Create an item
    create_response = await client.post(
        "/api/v1/items/",
        json={"name": "Delete Test"},
    )
    item_id = create_response.json()["data"]["id"]

    # Delete the item
    response = await client.delete(f"/api/v1/items/{item_id}")

    assert response.status_code == 204

    # Verify it's deleted
    get_response = await client.get(f"/api/v1/items/{item_id}")
    assert get_response.status_code == 404


@pytest.mark.asyncio
async def test_delete_item_not_found(tenant_authenticated_client: tuple[AsyncClient, dict]):
    """Test deleting a non-existent item."""
    client, _ = tenant_authenticated_client

    response = await client.delete("/api/v1/items/99999")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_tenant_isolation(client: AsyncClient):
    """Test that items are isolated by tenant."""
    # Register first user with tenant
    register1 = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "user1@example.com",
            "password": "TestP@ss123",
            "tenant_name": "Tenant 1",
        },
    )
    token1 = register1.json()["data"]["access_token"]

    # Register second user with different tenant
    register2 = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "user2@example.com",
            "password": "TestP@ss123",
            "tenant_name": "Tenant 2",
        },
    )
    token2 = register2.json()["data"]["access_token"]

    # Create item as user 1
    client.headers["Authorization"] = f"Bearer {token1}"
    create_response = await client.post(
        "/api/v1/items/",
        json={"name": "Tenant 1 Item"},
    )
    item_id = create_response.json()["data"]["id"]

    # Try to access item as user 2 (different tenant)
    client.headers["Authorization"] = f"Bearer {token2}"
    get_response = await client.get(f"/api/v1/items/{item_id}")

    # Should not find the item (tenant isolation)
    assert get_response.status_code == 404

    # List items as user 2 should be empty
    list_response = await client.get("/api/v1/items/")
    assert list_response.json()["data"] == []

    # Switch back to user 1 and verify item exists
    client.headers["Authorization"] = f"Bearer {token1}"
    list_response = await client.get("/api/v1/items/")
    assert len(list_response.json()["data"]) == 1
    assert list_response.json()["data"][0]["name"] == "Tenant 1 Item"
