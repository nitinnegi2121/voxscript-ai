"""
Transcription CRUD + dashboard stats API integration tests.

Strategy
────────
- In-memory MongoDB (mongomock-motor) behind FastAPI dependency overrides.
- A registered user logs in, hits the transcription endpoints via the
  TestClient with a Bearer token.
- A second user proves ownership isolation (403/404 on foreign records).
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from unittest.mock import AsyncMock
from unittest.mock import patch as _patch

import pytest
from mongomock_motor import AsyncMongoMockClient
from starlette.testclient import TestClient

import app.database as _db_module
from app.core.dependencies import (
    get_auth_service,
    get_db,
    get_transcription_service,
    get_user_repository,
)
from app.repositories.transcription_repository import MongoTranscriptionRepository
from app.repositories.user_repository import MongoUserRepository
from app.services.auth_service import AuthService
from app.services.transcription_service import TranscriptionService
from main import app


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures / helpers
# ══════════════════════════════════════════════════════════════════════════════

@contextmanager
def _api_ctx(mock_db):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_repository] = lambda: MongoUserRepository(mock_db)
    app.dependency_overrides[get_auth_service] = lambda: AuthService(
        MongoUserRepository(mock_db)
    )
    app.dependency_overrides[get_transcription_service] = lambda: TranscriptionService(
        MongoTranscriptionRepository(mock_db)
    )
    _db_module._database = mock_db
    try:
        with _patch("main.connect_db", new_callable=AsyncMock), \
             _patch("main.close_db", new_callable=AsyncMock):
            with TestClient(app, raise_server_exceptions=False) as tc:
                yield tc
    finally:
        app.dependency_overrides.clear()


def _register_and_login(mock_db, email="crud@example.com", password="Crud@1234"):
    loop = asyncio.new_event_loop()
    try:
        async def _run():
            from app.schemas.auth import LoginRequest, RegisterRequest
            svc = AuthService(MongoUserRepository(mock_db))
            await svc.register(RegisterRequest(
                name="CRUD Tester", email=email, password=password,
            ))
            result = await svc.login(LoginRequest(email=email, password=password))
            return result.access_token
        return loop.run_until_complete(_run())
    finally:
        loop.close()


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _create(tc, token, title, content, language="en", duration=42.5):
    return tc.post("/api/transcriptions", json={
        "title": title,
        "content": content,
        "language": language,
        "duration_seconds": duration,
    }, headers=_auth(token))


@pytest.fixture()
def env():
    mongo = AsyncMongoMockClient()
    db = mongo["voxscript_test"]
    alice = _register_and_login(db, "alice@example.com")
    bob = _register_and_login(db, "bob@example.com", password="Bob@12345")
    with _api_ctx(db) as tc:
        yield tc, db, alice, bob
    mongo.close()


# ══════════════════════════════════════════════════════════════════════════════
# CRUD
# ══════════════════════════════════════════════════════════════════════════════

class TestTranscriptionCRUD:

    def test_create_returns_201_with_fields(self, env):
        tc, db, alice, bob = env
        r = _create(tc, alice, "Team standup", "Hello everyone, aaj hum discuss karenge.", "hinglish", 42.5)
        assert r.status_code == 201
        body = r.json()
        assert body["title"] == "Team standup"
        assert body["language"] == "hinglish"
        assert body["duration_seconds"] == 42.5
        assert body["status"] == "completed"
        assert body["id"]
        assert body["created_at"]

    def test_create_requires_auth(self, env):
        tc, *_ = env
        r = tc.post("/api/transcriptions", json={
            "title": "x", "content": "y", "duration_seconds": 1.0,
        })
        assert r.status_code == 401

    def test_create_validation_error(self, env):
        tc, db, alice, _ = env
        r = tc.post("/api/transcriptions", json={
            "title": "", "content": "y", "duration_seconds": 1.0,
        }, headers=_auth(alice))
        assert r.status_code == 422

    def test_get_by_id_round_trip(self, env):
        tc, db, alice, _ = env
        created = _create(tc, alice, "Session A", "First content here.").json()
        r = tc.get(f"/api/transcriptions/{created['id']}", headers=_auth(alice))
        assert r.status_code == 200
        assert r.json()["content"] == "First content here."

    def test_get_missing_returns_404(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions/000000000000000000000000", headers=_auth(alice))
        assert r.status_code == 404

    def test_get_invalid_id_returns_404(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions/not-an-objectid", headers=_auth(alice))
        assert r.status_code == 404

    def test_update_renames(self, env):
        tc, db, alice, _ = env
        created = _create(tc, alice, "Old title", "Some content.").json()
        r = tc.put(f"/api/transcriptions/{created['id']}",
                   json={"title": "New title"}, headers=_auth(alice))
        assert r.status_code == 200
        body = r.json()
        assert body["title"] == "New title"
        assert body["content"] == "Some content."  # unchanged

    def test_update_edits_content(self, env):
        tc, db, alice, _ = env
        created = _create(tc, alice, "T", "Old content.").json()
        r = tc.put(f"/api/transcriptions/{created['id']}",
                   json={"content": "Edited content."}, headers=_auth(alice))
        assert r.status_code == 200
        assert r.json()["content"] == "Edited content."

    def test_delete_returns_204_then_404(self, env):
        tc, db, alice, _ = env
        created = _create(tc, alice, "To delete", "Bye.").json()
        r = tc.delete(f"/api/transcriptions/{created['id']}", headers=_auth(alice))
        assert r.status_code == 204
        r2 = tc.get(f"/api/transcriptions/{created['id']}", headers=_auth(alice))
        assert r2.status_code == 404

    def test_update_empty_body_rejected(self, env):
        tc, db, alice, _ = env
        created = _create(tc, alice, "T", "content").json()
        r = tc.put(f"/api/transcriptions/{created['id']}",
                   json={"title": ""}, headers=_auth(alice))
        assert r.status_code == 422


# ══════════════════════════════════════════════════════════════════════════════
# Listing, pagination, search
# ══════════════════════════════════════════════════════════════════════════════

class TestTranscriptionListing:

    def _seed(self, tc, token, n=5):
        for i in range(n):
            _create(tc, token, f"Item {i}", f"Content number {i} about topics.", "en", 10.0 + i)

    def test_list_returns_paginated_items(self, env):
        tc, db, alice, _ = env
        self._seed(tc, alice, 5)
        r = tc.get("/api/transcriptions", headers=_auth(alice))
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 5
        assert len(body["items"]) == 5
        assert body["page"] == 1
        assert body["total_pages"] == 1

    def test_pagination_page_2(self, env):
        tc, db, alice, _ = env
        self._seed(tc, alice, 5)
        r = tc.get("/api/transcriptions?page=2&page_size=3", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 5
        assert len(body["items"]) == 2
        assert body["total_pages"] == 2

    def test_search_matches_content(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Alpha", "The quick brown fox jumps.")
        _create(tc, alice, "Beta", "Namaste, aaj ka agenda kya hai.")
        r = tc.get("/api/transcriptions?search=namaste", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "Beta"

    def test_search_matches_title(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Quarterly review", "Numbers discussion.")
        _create(tc, alice, "Other", "Numbers discussion.")
        r = tc.get("/api/transcriptions?search=quarterly", headers=_auth(alice))
        assert r.json()["total"] == 1

    def test_sort_newest_first(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "First", "one")
        _create(tc, alice, "Second", "two")
        r = tc.get("/api/transcriptions?sort=newest", headers=_auth(alice))
        titles = [i["title"] for i in r.json()["items"]]
        # Created seconds apart; newest first ⇒ Second before First
        assert titles.index("Second") < titles.index("First")

    def test_empty_list_for_new_user(self, env):
        tc, db, alice, bob = env
        r = tc.get("/api/transcriptions", headers=_auth(bob))
        assert r.status_code == 200
        assert r.json()["total"] == 0


# ══════════════════════════════════════════════════════════════════════════════
# Ownership isolation
# ══════════════════════════════════════════════════════════════════════════════

class TestOwnership:

    def test_bob_cannot_read_alice_transcription(self, env):
        tc, db, alice, bob = env
        created = _create(tc, alice, "Alice's private", "Secret content.").json()
        r = tc.get(f"/api/transcriptions/{created['id']}", headers=_auth(bob))
        assert r.status_code in (403, 404)

    def test_bob_cannot_update_alice_transcription(self, env):
        tc, db, alice, bob = env
        created = _create(tc, alice, "Alice's private", "Secret content.").json()
        r = tc.put(f"/api/transcriptions/{created['id']}",
                   json={"title": "Hacked"}, headers=_auth(bob))
        assert r.status_code in (403, 404)

    def test_bob_cannot_delete_alice_transcription(self, env):
        tc, db, alice, bob = env
        created = _create(tc, alice, "Alice's private", "Secret content.").json()
        r = tc.delete(f"/api/transcriptions/{created['id']}", headers=_auth(bob))
        assert r.status_code in (403, 404)
        # Alice still has it
        r2 = tc.get(f"/api/transcriptions/{created['id']}", headers=_auth(alice))
        assert r2.status_code == 200

    def test_listing_is_per_user(self, env):
        tc, db, alice, bob = env
        _create(tc, alice, "Alice 1", "a1")
        _create(tc, alice, "Alice 2", "a2")
        _create(tc, bob, "Bob 1", "b1")
        assert tc.get("/api/transcriptions", headers=_auth(alice)).json()["total"] == 2
        assert tc.get("/api/transcriptions", headers=_auth(bob)).json()["total"] == 1


# ══════════════════════════════════════════════════════════════════════════════
# Dashboard stats
# ══════════════════════════════════════════════════════════════════════════════

class TestDashboardStats:

    def test_stats_empty(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions/stats", headers=_auth(alice))
        assert r.status_code == 200
        body = r.json()
        assert body["total_transcriptions"] == 0
        assert body["total_duration_seconds"] == 0.0
        assert body["total_words"] == 0
        assert body["recent"] == []

    def test_stats_aggregates(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "A", "one two three", "en", 10.0)      # 3 words
        _create(tc, alice, "B", "four five", "hinglish", 30.0)    # 2 words
        _create(tc, alice, "C", "six", "hi", 20.0)                # 1 word
        r = tc.get("/api/transcriptions/stats", headers=_auth(alice))
        assert r.status_code == 200
        body = r.json()
        assert body["total_transcriptions"] == 3
        assert body["total_duration_seconds"] == 60.0
        assert abs(body["average_duration_seconds"] - 20.0) < 0.01
        assert body["total_words"] == 6
        langs = {l["language"]: l["count"] for l in body["languages"]}
        assert langs == {"en": 1, "hinglish": 1, "hi": 1}
        # Recent capped at 5, sorted newest first
        assert len(body["recent"]) == 3

    def test_stats_require_auth(self, env):
        tc, *_ = env
        r = tc.get("/api/transcriptions/stats")
        assert r.status_code == 401

    def test_stats_isolated_per_user(self, env):
        tc, db, alice, bob = env
        _create(tc, alice, "A", "one two", "en", 10.0)
        r = tc.get("/api/transcriptions/stats", headers=_auth(bob))
        assert r.json()["total_transcriptions"] == 0


# ══════════════════════════════════════════════════════════════════════════════
# Input Sanitization Tests for Transcriptions
# ══════════════════════════════════════════════════════════════════════════════

class TestTranscriptionSanitization:
    """Test that transcription inputs are properly sanitized."""

    async def test_create_title_with_control_chars_removed(
        self, test_client: AsyncClient, auth_headers: dict[str, str]
    ):
        """Control characters in title should be removed."""
        resp = await test_client.post(
            "/api/transcriptions",
            json={
                "title": "Meeting\x00\x01Notes",  # Control chars
                "content": "Discussion about project.",
                "language": "en",
                "duration_seconds": 60.0,
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        # Control chars should be replaced with spaces
        assert data["title"] == "Meeting Notes"

    async def test_create_title_with_zero_width_space(
        self, test_client: AsyncClient, auth_headers: dict[str, str]
    ):
        """Zero-width spaces in title should be replaced."""
        resp = await test_client.post(
            "/api/transcriptions",
            json={
                "title": "Project\u200BUpdate",  # Zero-width space
                "content": "Status update meeting.",
                "language": "en",
                "duration_seconds": 45.0,
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["title"] == "Project Update"

    async def test_create_content_with_excessive_newlines_normalized(
        self, test_client: AsyncClient, auth_headers: dict[str, str]
    ):
        """Excessive newlines in content should be normalized."""
        resp = await test_client.post(
            "/api/transcriptions",
            json={
                "title": "Multiline Test",
                "content": "Para 1\n\n\n\n\nPara 2",  # 5 newlines
                "language": "en",
                "duration_seconds": 30.0,
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        # Should be normalized to max 2 newlines
        assert data["content"] == "Para 1\n\nPara 2"

    async def test_create_preserves_hindi_in_content(
        self, test_client: AsyncClient, auth_headers: dict[str, str]
    ):
        """Hindi text in content should be preserved."""
        hindi_content = "नमस्ते\nआज मौसम अच्छा है"
        resp = await test_client.post(
            "/api/transcriptions",
            json={
                "title": "Hindi Test",
                "content": hindi_content,
                "language": "hi",
                "duration_seconds": 20.0,
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["content"] == hindi_content

    async def test_create_preserves_emojis_in_content(
        self, test_client: AsyncClient, auth_headers: dict[str, str]
    ):
        """Emojis in content should be preserved."""
        emoji_content = "Great meeting! 😊\nCoffee break ☕"
        resp = await test_client.post(
            "/api/transcriptions",
            json={
                "title": "Emoji Test",
                "content": emoji_content,
                "language": "en",
                "duration_seconds": 15.0,
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["content"] == emoji_content

    async def test_update_title_sanitized(
        self, test_client: AsyncClient, auth_headers: dict[str, str]
    ):
        """Updating title should sanitize input."""
        # Create a transcription first
        create_resp = await test_client.post(
            "/api/transcriptions",
            json={
                "title": "Original Title",
                "content": "Some content",
                "language": "en",
                "duration_seconds": 10.0,
            },
            headers=auth_headers,
        )
        assert create_resp.status_code == 201
        transcription_id = create_resp.json()["id"]

        # Update with control characters in title
        update_resp = await test_client.put(
            f"/api/transcriptions/{transcription_id}",
            json={"title": "New\x00\x01Title"},
            headers=auth_headers,
        )
        assert update_resp.status_code == 200
        data = update_resp.json()
        assert data["title"] == "New Title"

    async def test_search_query_sanitized(
        self, test_client: AsyncClient, auth_headers: dict[str, str]
    ):
        """Search queries should be sanitized."""
        # Create a transcription to search for
        await test_client.post(
            "/api/transcriptions",
            json={
                "title": "Searchable Content",
                "content": "This is test content for searching.",
                "language": "en",
                "duration_seconds": 20.0,
            },
            headers=auth_headers,
        )

        # Search with control characters
        search_resp = await test_client.get(
            "/api/transcriptions",
            params={"search": "test\x00\x01content"},
            headers=auth_headers,
        )
        assert search_resp.status_code == 200
        # Should work despite control chars (sanitized on backend)
        data = search_resp.json()
        assert data["total"] >= 1

    async def test_create_content_preserves_legitimate_newlines(
        self, test_client: AsyncClient, auth_headers: dict[str, str]
    ):
        """Legitimate paragraph breaks should be preserved."""
        content_with_breaks = "Introduction\n\nMain point 1\n\nConclusion"
        resp = await test_client.post(
            "/api/transcriptions",
            json={
                "title": "Structured Content",
                "content": content_with_breaks,
                "language": "en",
                "duration_seconds": 60.0,
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        # Double newlines (paragraph breaks) should be preserved
        assert data["content"] == content_with_breaks
