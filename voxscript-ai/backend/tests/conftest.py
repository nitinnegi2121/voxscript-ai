"""
Pytest configuration and shared fixtures.

Strategy:
  - mongomock_motor replaces the real Motor client so tests run
    without a live MongoDB instance.
  - The FastAPI app's dependency overrides replace get_db(),
    get_user_repository(), and get_auth_service() with
    in-memory versions backed by mongomock.
  - Settings are overridden via environment variables so the
    test JWT secret is deterministic.
"""
from __future__ import annotations

import os
import pytest
import pytest_asyncio

# ── Force test environment before any app import ──────────────────────────────
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("MONGODB_URL", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "voxscript_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-pytest-do-not-use-in-prod")
os.environ.setdefault("JWT_EXPIRE_MINUTES", "60")
os.environ.setdefault("GEMINI_API_KEY", "test-gemini-key")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:3000")

from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

from app.core.config import get_settings
from app.core.dependencies import get_db, get_user_repository, get_auth_service
from app.repositories.user_repository import MongoUserRepository
from app.services.auth_service import AuthService
from main import app


# ── Reset lru_cache between test sessions ─────────────────────────────────────
@pytest.fixture(autouse=True, scope="session")
def reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# ── In-memory MongoDB ─────────────────────────────────────────────────────────
@pytest_asyncio.fixture()
async def mock_db():
    """Provide a fresh mongomock database for each test."""
    client = AsyncMongoMockClient()
    db = client["voxscript_test"]
    yield db
    client.close()


# ── Dependency overrides ──────────────────────────────────────────────────────
@pytest_asyncio.fixture()
async def test_client(mock_db):
    """
    AsyncClient wired to the FastAPI app with:
      - real MongoUserRepository backed by mongomock
      - real AuthService
      - no live MongoDB required
    """
    def override_get_db():
        return mock_db

    def override_get_user_repo():
        return MongoUserRepository(mock_db)

    def override_get_auth_service():
        return AuthService(MongoUserRepository(mock_db))

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_user_repository] = override_get_user_repo
    app.dependency_overrides[get_auth_service] = override_get_auth_service

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()


# ── Convenience: register + login a user, return token ───────────────────────
@pytest_asyncio.fixture()
async def auth_headers(test_client: AsyncClient) -> dict:
    """Register a test user and return Bearer auth headers."""
    await test_client.post(
        "/api/auth/register",
        json={
            "name": "Test User",
            "email": "test@example.com",
            "password": "TestPass1",
        },
    )
    login = await test_client.post(
        "/api/auth/login",
        json={"email": "test@example.com", "password": "TestPass1"},
    )
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
