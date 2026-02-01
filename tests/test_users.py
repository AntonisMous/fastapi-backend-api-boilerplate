# tests/test_users.py
"""
Tests for user management endpoints.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_get_current_user(authenticated_client: tuple[AsyncClient, dict]):
    """Test getting current user profile."""
    client, tokens = authenticated_client

    response = await client.get("/api/v1/users/me")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["email"] == "test@example.com"
    assert data["data"]["is_active"] is True


@pytest.mark.asyncio
async def test_get_current_user_unauthorized(client: AsyncClient):
    """Test getting current user without auth fails."""
    response = await client.get("/api/v1/users/me")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_users_as_admin(superuser_client: tuple[AsyncClient, dict]):
    """Test listing users as admin."""
    client, tokens = superuser_client

    response = await client.get("/api/v1/users/")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "data" in data
    assert "meta" in data
    assert "pagination" in data["meta"]


@pytest.mark.asyncio
async def test_list_users_as_regular_user(authenticated_client: tuple[AsyncClient, dict]):
    """Test listing users as regular user fails."""
    client, tokens = authenticated_client

    response = await client.get("/api/v1/users/")

    assert response.status_code == 403
    assert "Not enough permissions" in response.json()["detail"]


@pytest.mark.asyncio
async def test_list_users_unauthorized(client: AsyncClient):
    """Test listing users without auth fails."""
    response = await client.get("/api/v1/users/")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_update_user_as_admin(superuser_client: tuple[AsyncClient, dict]):
    """Test updating a user as admin."""
    client, tokens = superuser_client

    # First create a user to update
    from app.features.users.model import User
    from app.core.security import hash_password

    user = await User.create(
        email="toupdate@example.com",
        hashed_password=hash_password("P@ssword123"),
        is_active=True,
    )

    response = await client.put(
        f"/api/v1/users/{user.id}",
        json={"email": "updated@example.com"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["email"] == "updated@example.com"


@pytest.mark.asyncio
async def test_update_user_password_as_admin(superuser_client: tuple[AsyncClient, dict]):
    """Test updating a user's password as admin."""
    client, tokens = superuser_client

    from app.features.users.model import User
    from app.core.security import hash_password, verify_password

    user = await User.create(
        email="passupdate@example.com",
        hashed_password=hash_password("OldP@ss123"),
        is_active=True,
    )

    response = await client.put(
        f"/api/v1/users/{user.id}",
        json={"password": "NewP@ss123"},
    )

    assert response.status_code == 200

    # Verify password was hashed
    await user.refresh_from_db()
    assert verify_password("NewP@ss123", user.hashed_password)


@pytest.mark.asyncio
async def test_update_user_not_found(superuser_client: tuple[AsyncClient, dict]):
    """Test updating non-existent user fails."""
    client, tokens = superuser_client

    response = await client.put(
        "/api/v1/users/99999",
        json={"email": "updated@example.com"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_deactivate_user_as_admin(superuser_client: tuple[AsyncClient, dict]):
    """Test deactivating a user as admin."""
    client, tokens = superuser_client

    from app.features.users.model import User
    from app.core.security import hash_password

    user = await User.create(
        email="todeactivate@example.com",
        hashed_password=hash_password("P@ssword123"),
        is_active=True,
    )

    response = await client.delete(f"/api/v1/users/{user.id}")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["data"]["is_active"] is False


@pytest.mark.asyncio
async def test_deactivate_user_as_regular_user(authenticated_client: tuple[AsyncClient, dict]):
    """Test deactivating a user as regular user fails."""
    client, tokens = authenticated_client

    response = await client.delete("/api/v1/users/1")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_pagination(superuser_client: tuple[AsyncClient, dict]):
    """Test user list pagination."""
    client, tokens = superuser_client

    from app.features.users.model import User
    from app.core.security import hash_password

    # Create multiple users
    for i in range(15):
        await User.create(
            email=f"user{i}@example.com",
            hashed_password=hash_password("P@ssword123"),
            is_active=True,
        )

    # Get first page
    response = await client.get("/api/v1/users/?page=1&page_size=10")
    data = response.json()

    assert data["meta"]["pagination"]["page"] == 1
    assert data["meta"]["pagination"]["page_size"] == 10
    assert data["meta"]["pagination"]["has_next"] is True
    assert len(data["data"]) == 10

    # Get second page
    response = await client.get("/api/v1/users/?page=2&page_size=10")
    data = response.json()

    assert data["meta"]["pagination"]["page"] == 2
    assert data["meta"]["pagination"]["has_previous"] is True
