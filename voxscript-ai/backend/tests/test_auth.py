"""
Auth endpoint tests.

Covers:
  - Registration (happy path, duplicate email, validation errors)
  - Login (happy path, wrong password, unknown email)
  - JWT token structure
  - GET /api/auth/me (authenticated and unauthenticated)
  - Protected route with expired / tampered token
"""
from __future__ import annotations

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio


# ══════════════════════════════════════════════════════════════════════════════
# Registration
# ══════════════════════════════════════════════════════════════════════════════

class TestRegister:

    async def test_register_success(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={
                "name": "Priya Sharma",
                "email": "priya@example.com",
                "password": "SecureP@ss1",
            },
        )
        assert resp.status_code == 201
        body = resp.json()
        assert "access_token" in body
        assert body["token_type"] == "bearer"
        assert body["expires_in"] > 0
        assert body["user"]["email"] == "priya@example.com"
        assert body["user"]["name"] == "Priya Sharma"
        # Password must never appear in the response
        assert "password" not in str(body)
        assert "hashed_password" not in str(body)

    async def test_register_duplicate_email(self, test_client: AsyncClient):
        payload = {
            "name": "Ravi Kumar",
            "email": "duplicate@example.com",
            "password": "SecureP@ss1",
        }
        await test_client.post("/api/auth/register", json=payload)
        resp = await test_client.post("/api/auth/register", json=payload)
        assert resp.status_code == 409
        assert "already registered" in resp.json()["detail"].lower()

    async def test_register_email_case_insensitive(self, test_client: AsyncClient):
        """Emails stored as lowercase; registering UPPER@EXAMPLE.COM then
        lower@example.com should clash."""
        await test_client.post(
            "/api/auth/register",
            json={"name": "Alice", "email": "CASE@EXAMPLE.COM", "password": "TestP@ss1"},
        )
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "Bobby", "email": "case@example.com", "password": "TestP@ss1"},
        )
        assert resp.status_code == 409

    async def test_register_missing_name(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"email": "a@example.com", "password": "TestP@ss1"},
        )
        assert resp.status_code == 422

    async def test_register_invalid_email(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "X", "email": "not-an-email", "password": "TestP@ss1"},
        )
        assert resp.status_code == 422

    async def test_register_weak_password_no_uppercase(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "X", "email": "x@example.com", "password": "nouppercase1"},
        )
        assert resp.status_code == 422

    async def test_register_weak_password_no_digit(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "X", "email": "x@example.com", "password": "NoDigitPass"},
        )
        assert resp.status_code == 422

    async def test_register_password_too_short(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "X", "email": "x@example.com", "password": "Sh0rt"},
        )
        assert resp.status_code == 422

    async def test_register_name_too_short(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "X", "email": "x@example.com", "password": "ValidP@ss1"},
        )
        assert resp.status_code == 422


# ══════════════════════════════════════════════════════════════════════════════
# Login
# ══════════════════════════════════════════════════════════════════════════════

class TestLogin:

    async def test_login_success(self, test_client: AsyncClient):
        await test_client.post(
            "/api/auth/register",
            json={"name": "Login User", "email": "login@example.com", "password": "LoginP@ss1"},
        )
        resp = await test_client.post(
            "/api/auth/login",
            json={"email": "login@example.com", "password": "LoginP@ss1"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "access_token" in body
        assert body["user"]["email"] == "login@example.com"

    async def test_login_wrong_password(self, test_client: AsyncClient):
        await test_client.post(
            "/api/auth/register",
            json={"name": "WP User", "email": "wp@example.com", "password": "CorrectP@ss1"},
        )
        resp = await test_client.post(
            "/api/auth/login",
            json={"email": "wp@example.com", "password": "WrongP@ss1"},
        )
        assert resp.status_code == 401
        assert "invalid" in resp.json()["detail"].lower()

    async def test_login_unknown_email(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/login",
            json={"email": "ghost@example.com", "password": "GhostP@ss1"},
        )
        assert resp.status_code == 401

    async def test_login_same_error_message_for_wrong_email_and_password(
        self, test_client: AsyncClient
    ):
        """Both bad-email and bad-password must return the same message
        to prevent user enumeration."""
        await test_client.post(
            "/api/auth/register",
            json={"name": "E", "email": "enum@example.com", "password": "EnumP@ss1"},
        )
        bad_email = await test_client.post(
            "/api/auth/login",
            json={"email": "notexist@example.com", "password": "EnumP@ss1"},
        )
        bad_pass = await test_client.post(
            "/api/auth/login",
            json={"email": "enum@example.com", "password": "WrongP@ss1"},
        )
        assert bad_email.json()["detail"] == bad_pass.json()["detail"]

    async def test_login_missing_fields(self, test_client: AsyncClient):
        resp = await test_client.post("/api/auth/login", json={"email": "a@b.com"})
        assert resp.status_code == 422


# ══════════════════════════════════════════════════════════════════════════════
# JWT token structure
# ══════════════════════════════════════════════════════════════════════════════

class TestJWT:

    async def test_token_is_three_part_jwt(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "JWT User", "email": "jwt@example.com", "password": "JwtP@ss1"},
        )
        token = resp.json()["access_token"]
        parts = token.split(".")
        assert len(parts) == 3, "JWT must have header.payload.signature"

    async def test_token_expires_in_is_positive(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "EXP User", "email": "exp@example.com", "password": "ExpP@ss1"},
        )
        assert resp.json()["expires_in"] > 0

    async def test_tampered_token_rejected(self, test_client: AsyncClient):
        resp = await test_client.post(
            "/api/auth/register",
            json={"name": "T User", "email": "tamper@example.com", "password": "TamperP@ss1"},
        )
        token = resp.json()["access_token"]
        tampered = token[:-4] + "XXXX"
        me_resp = await test_client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {tampered}"},
        )
        assert me_resp.status_code == 401

    async def test_malformed_token_rejected(self, test_client: AsyncClient):
        resp = await test_client.get(
            "/api/auth/me",
            headers={"Authorization": "Bearer not.a.real.jwt"},
        )
        assert resp.status_code == 401

    async def test_missing_auth_header_rejected(self, test_client: AsyncClient):
        resp = await test_client.get("/api/auth/me")
        # auto_error=False on HTTPBearer means our own handler raises 401
        assert resp.status_code == 401


# ══════════════════════════════════════════════════════════════════════════════
# GET /api/auth/me
# ══════════════════════════════════════════════════════════════════════════════

class TestMe:

    async def test_me_returns_correct_user(
        self, test_client: AsyncClient, auth_headers: dict
    ):
        resp = await test_client.get("/api/auth/me", headers=auth_headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["email"] == "test@example.com"
        assert body["name"] == "Test User"
        assert "id" in body
        assert "hashed_password" not in body

    async def test_me_without_token_returns_401_or_403(self, test_client: AsyncClient):
        resp = await test_client.get("/api/auth/me")
        assert resp.status_code in (401, 403)

    async def test_two_users_get_own_data(self, test_client: AsyncClient):
        """Ensure /me returns the data of the token owner, not another user."""
        await test_client.post(
            "/api/auth/register",
            json={"name": "Alice", "email": "alice@example.com", "password": "AliceP@ss1"},
        )
        await test_client.post(
            "/api/auth/register",
            json={"name": "Bob", "email": "bob@example.com", "password": "BobP@ss1"},
        )
        alice_login = await test_client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "AliceP@ss1"},
        )
        bob_login = await test_client.post(
            "/api/auth/login",
            json={"email": "bob@example.com", "password": "BobP@ss1"},
        )

        alice_me = await test_client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {alice_login.json()['access_token']}"},
        )
        bob_me = await test_client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {bob_login.json()['access_token']}"},
        )

        assert alice_me.json()["email"] == "alice@example.com"
        assert bob_me.json()["email"] == "bob@example.com"
        assert alice_me.json()["id"] != bob_me.json()["id"]


# ══════════════════════════════════════════════════════════════════════════════
# Health endpoint
# ══════════════════════════════════════════════════════════════════════════════

class TestHealth:

    async def test_health_returns_200(self, test_client: AsyncClient):
        resp = await test_client.get("/health")
        # May be 200 (db ok) or 503 (db not reachable in test env)
        assert resp.status_code in (200, 503)
        body = resp.json()
        assert "status" in body
        assert "database" in body


# ══════════════════════════════════════════════════════════════════════════════
# Input Sanitization Tests
# ══════════════════════════════════════════════════════════════════════════════

class TestInputSanitization:
    """Test that user inputs are sanitized to remove control characters."""

    async def test_register_name_with_control_chars_removed(
        self, test_client: AsyncClient
    ):
        """Control characters in name should be removed."""
        resp = await test_client.post(
            "/api/auth/register",
            json={
                "name": "John\x00\x01Doe",  # Contains null byte and SOH
                "email": "sanitize1@example.com",
                "password": "SecureP@ss1",
            },
        )
        assert resp.status_code == 201
        user_data = resp.json()
        # Control chars should be replaced with spaces and normalized
        assert user_data["user"]["name"] == "John Doe"

    async def test_register_name_with_zero_width_space(
        self, test_client: AsyncClient
    ):
        """Zero-width spaces should be replaced with normal spaces."""
        resp = await test_client.post(
            "/api/auth/register",
            json={
                "name": "Jane\u200BSmith",  # Contains zero-width space
                "email": "sanitize2@example.com",
                "password": "SecureP@ss1",
            },
        )
        assert resp.status_code == 201
        user_data = resp.json()
        # Zero-width space should become normal space
        assert user_data["user"]["name"] == "Jane Smith"

    async def test_register_name_with_excessive_whitespace(
        self, test_client: AsyncClient
    ):
        """Excessive whitespace should be normalized."""
        resp = await test_client.post(
            "/api/auth/register",
            json={
                "name": "  Bob    Johnson  ",  # Extra spaces
                "email": "sanitize3@example.com",
                "password": "SecureP@ss1",
            },
        )
        assert resp.status_code == 201
        user_data = resp.json()
        # Spaces should be normalized
        assert user_data["user"]["name"] == "Bob Johnson"

    async def test_register_name_preserves_hindi(
        self, test_client: AsyncClient
    ):
        """Hindi characters in names should be preserved."""
        resp = await test_client.post(
            "/api/auth/register",
            json={
                "name": "राज कुमार",  # Hindi name
                "email": "sanitize4@example.com",
                "password": "SecureP@ss1",
            },
        )
        assert resp.status_code == 201
        user_data = resp.json()
        # Hindi text should be preserved
        assert user_data["user"]["name"] == "राज कुमार"

    async def test_register_name_preserves_emojis(
        self, test_client: AsyncClient
    ):
        """Emojis in names should be preserved."""
        resp = await test_client.post(
            "/api/auth/register",
            json={
                "name": "Alex 😊",  # Name with emoji
                "email": "sanitize5@example.com",
                "password": "SecureP@ss1",
            },
        )
        assert resp.status_code == 201
        user_data = resp.json()
        # Emoji should be preserved
        assert user_data["user"]["name"] == "Alex 😊"

    async def test_register_name_all_control_chars_rejected(
        self, test_client: AsyncClient
    ):
        """Name with only control characters should be rejected."""
        resp = await test_client.post(
            "/api/auth/register",
            json={
                "name": "\x00\x01\x02",  # Only control chars
                "email": "sanitize6@example.com",
                "password": "SecureP@ss1",
            },
        )
        # Should fail validation (blank after sanitization)
        assert resp.status_code == 422
