# tests/conftest.py
"""
Pytest configuration and fixtures for testing.
"""

import asyncio
from typing import AsyncGenerator, Generator

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from tortoise import Tortoise

from app.main import app
from app.core.settings_factory import get_settings

settings = get_settings()


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="function")
async def init_db():
    """Initialize test database using SQLite for isolation."""
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={"models": [
            "app.features.users.model",
            "app.features.tenants.model",
            "app.features.items.model",
            "app.features.task_logs.model",
            "app.features.task_logs.dlq_model",
            "app.features.audit.model",
            "app.features.api_keys.model",
            "app.features.feature_flags.model",
            "app.features.webhooks.model",
            "app.features.files.model",
            "app.features.email.model",
            "app.features.oauth.model",
            "app.features.mfa.model",
            "app.features.sessions.model",
            "app.features.password_policy.model",
            "app.features.ip_filter.model",
            "app.features.notifications.model",
            "app.features.impersonation.model",
            "app.features.security.activity_detection",
            "app.features.privacy.model",
        ]},
    )
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest_asyncio.fixture(scope="function")
async def client(init_db) -> AsyncGenerator[AsyncClient, None]:
    """Create an async test client."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture(scope="function")
async def authenticated_client(client: AsyncClient) -> AsyncGenerator[tuple[AsyncClient, dict], None]:
    """Create an authenticated test client with a test user."""
    # Register a test user
    register_response = await client.post(
        "/api/v1/auth/register",
        json={"email": "test@example.com", "password": "TestP@ss123"},
    )
    tokens = register_response.json()["data"]

    # Add auth header
    client.headers["Authorization"] = f"Bearer {tokens['access_token']}"

    yield client, tokens


@pytest_asyncio.fixture(scope="function")
async def superuser_client(client: AsyncClient, init_db) -> AsyncGenerator[tuple[AsyncClient, dict], None]:
    """Create an authenticated test client with a superuser."""
    from app.features.users.model import User
    from app.core.security import hash_password, create_access_token, create_refresh_token

    # Create a superuser directly in the database
    user = await User.create(
        email="admin@example.com",
        hashed_password=hash_password("AdminP@ss123"),
        is_active=True,
        is_superuser=True,
    )

    tokens = {
        "access_token": create_access_token({"sub": str(user.id)}),
        "refresh_token": create_refresh_token({"sub": str(user.id)}),
    }

    # Add auth header
    client.headers["Authorization"] = f"Bearer {tokens['access_token']}"

    yield client, tokens


@pytest_asyncio.fixture(scope="function")
async def tenant_authenticated_client(client: AsyncClient) -> AsyncGenerator[tuple[AsyncClient, dict], None]:
    """Create an authenticated test client with a test user that has a tenant."""
    # Register a test user with a tenant
    register_response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "tenant_user@example.com",
            "password": "TestP@ss123",
            "tenant_name": "Test Tenant",
        },
    )
    tokens = register_response.json()["data"]

    # Add auth header
    client.headers["Authorization"] = f"Bearer {tokens['access_token']}"

    yield client, tokens


@pytest_asyncio.fixture(scope="function")
async def admin_client(client: AsyncClient, init_db) -> AsyncGenerator[tuple[AsyncClient, dict, "User"], None]:
    """Create an authenticated test client with an admin user."""
    from app.features.users.model import User
    from app.features.tenants.model import Tenant
    from app.core.security import hash_password, create_access_token, create_refresh_token

    # Create a tenant
    tenant = await Tenant.create(name="Admin Tenant")

    # Create an admin user
    user = await User.create(
        email="admin@example.com",
        hashed_password=hash_password("AdminP@ss123"),
        is_active=True,
        is_superuser=True,
        tenant=tenant,
    )

    tokens = {
        "access_token": create_access_token({"sub": str(user.id)}),
        "refresh_token": create_refresh_token({"sub": str(user.id)}),
    }

    client.headers["Authorization"] = f"Bearer {tokens['access_token']}"

    yield client, tokens, user


@pytest_asyncio.fixture(scope="function")
async def regular_user(init_db) -> AsyncGenerator["User", None]:
    """Create a regular user for testing."""
    from app.features.users.model import User
    from app.features.tenants.model import Tenant
    from app.core.security import hash_password

    tenant = await Tenant.create(name="Test Tenant")
    user = await User.create(
        email="regular@example.com",
        hashed_password=hash_password("TestP@ss123"),
        is_active=True,
        is_superuser=False,
        tenant=tenant,
    )

    yield user
