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
# Enhanced Query Features (PR #4)
# ══════════════════════════════════════════════════════════════════════════════

class TestEnhancedSorting:
    """Test multi-field sorting with backward compatibility."""
    
    def test_sort_by_duration_desc(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Short", "content", "en", 10.0)
        _create(tc, alice, "Medium", "content", "en", 50.0)
        _create(tc, alice, "Long", "content", "en", 100.0)
        r = tc.get("/api/transcriptions?sort=duration_desc", headers=_auth(alice))
        assert r.status_code == 200
        titles = [item["title"] for item in r.json()["items"]]
        assert titles == ["Long", "Medium", "Short"]
    
    def test_sort_by_duration_asc(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Short", "content", "en", 10.0)
        _create(tc, alice, "Long", "content", "en", 100.0)
        r = tc.get("/api/transcriptions?sort=duration_asc", headers=_auth(alice))
        titles = [item["title"] for item in r.json()["items"]]
        assert titles == ["Short", "Long"]
    
    def test_sort_by_title_asc(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Zebra", "content")
        _create(tc, alice, "Apple", "content")
        _create(tc, alice, "Mango", "content")
        r = tc.get("/api/transcriptions?sort=title_asc", headers=_auth(alice))
        titles = [item["title"] for item in r.json()["items"]]
        assert titles == ["Apple", "Mango", "Zebra"]
    
    def test_sort_by_title_desc(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Apple", "content")
        _create(tc, alice, "Zebra", "content")
        r = tc.get("/api/transcriptions?sort=title_desc", headers=_auth(alice))
        titles = [item["title"] for item in r.json()["items"]]
        assert titles == ["Zebra", "Apple"]
    
    def test_backward_compat_newest(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "First", "content")
        _create(tc, alice, "Second", "content")
        r = tc.get("/api/transcriptions?sort=newest", headers=_auth(alice))
        assert r.status_code == 200
        titles = [item["title"] for item in r.json()["items"]]
        assert titles.index("Second") < titles.index("First")
    
    def test_backward_compat_oldest(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "First", "content")
        _create(tc, alice, "Second", "content")
        r = tc.get("/api/transcriptions?sort=oldest", headers=_auth(alice))
        titles = [item["title"] for item in r.json()["items"]]
        assert titles.index("First") < titles.index("Second")
    
    def test_explicit_created_at_desc(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "A", "content")
        _create(tc, alice, "B", "content")
        r = tc.get("/api/transcriptions?sort=created_at_desc", headers=_auth(alice))
        titles = [item["title"] for item in r.json()["items"]]
        assert titles.index("B") < titles.index("A")
    
    def test_default_sort_is_newest(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "First", "content")
        _create(tc, alice, "Last", "content")
        r = tc.get("/api/transcriptions", headers=_auth(alice))
        titles = [item["title"] for item in r.json()["items"]]
        assert titles.index("Last") < titles.index("First")


class TestLanguageFiltering:
    """Test filtering by language."""
    
    def test_filter_single_language(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "English doc", "Hello world", "en")
        _create(tc, alice, "Hindi doc", "Namaste duniya", "hi")
        _create(tc, alice, "Hinglish doc", "Hello duniya", "hinglish")
        r = tc.get("/api/transcriptions?languages=hi", headers=_auth(alice))
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["language"] == "hi"
    
    def test_filter_multiple_languages(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "English doc", "content", "en")
        _create(tc, alice, "Hindi doc", "content", "hi")
        _create(tc, alice, "Spanish doc", "content", "es")
        r = tc.get("/api/transcriptions?languages=en,hi", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 2
        languages = {item["language"] for item in body["items"]}
        assert languages == {"en", "hi"}
    
    def test_language_filter_case_insensitive(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Doc", "content", "EN")
        r = tc.get("/api/transcriptions?languages=en", headers=_auth(alice))
        assert r.json()["total"] == 1
    
    def test_nonexistent_language_returns_empty(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Doc", "content", "en")
        r = tc.get("/api/transcriptions?languages=xyz", headers=_auth(alice))
        assert r.json()["total"] == 0
    
    def test_language_filter_with_whitespace(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Doc1", "content", "en")
        _create(tc, alice, "Doc2", "content", "hi")
        r = tc.get("/api/transcriptions?languages=en,%20hi", headers=_auth(alice))
        assert r.json()["total"] == 2


class TestStatusFiltering:
    """Test filtering by transcription status."""
    
    def test_filter_by_completed_status(self, env):
        tc, db, alice, _ = env
        # All created transcriptions have status="completed"
        _create(tc, alice, "Doc", "content")
        r = tc.get("/api/transcriptions?status=completed", headers=_auth(alice))
        assert r.status_code == 200
        assert r.json()["total"] == 1
    
    def test_filter_by_error_status_returns_empty(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Doc", "content")
        r = tc.get("/api/transcriptions?status=error", headers=_auth(alice))
        assert r.json()["total"] == 0


class TestDurationFiltering:
    """Test filtering by duration ranges."""
    
    def test_filter_min_duration(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Short", "content", "en", 10.0)
        _create(tc, alice, "Medium", "content", "en", 50.0)
        _create(tc, alice, "Long", "content", "en", 100.0)
        r = tc.get("/api/transcriptions?min_duration=50", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 2
        titles = {item["title"] for item in body["items"]}
        assert titles == {"Medium", "Long"}
    
    def test_filter_max_duration(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Short", "content", "en", 10.0)
        _create(tc, alice, "Long", "content", "en", 100.0)
        r = tc.get("/api/transcriptions?max_duration=50", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "Short"
    
    def test_filter_duration_range(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Very Short", "content", "en", 5.0)
        _create(tc, alice, "Short", "content", "en", 20.0)
        _create(tc, alice, "Medium", "content", "en", 50.0)
        _create(tc, alice, "Long", "content", "en", 150.0)
        r = tc.get("/api/transcriptions?min_duration=15&max_duration=100", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 2
        titles = {item["title"] for item in body["items"]}
        assert titles == {"Short", "Medium"}
    
    def test_min_greater_than_max_duration_rejected(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions?min_duration=100&max_duration=50", headers=_auth(alice))
        assert r.status_code == 422
    
    def test_zero_duration_filtering(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Zero", "content", "en", 0.0)
        _create(tc, alice, "Positive", "content", "en", 10.0)
        r = tc.get("/api/transcriptions?min_duration=0&max_duration=5", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "Zero"


class TestWordCountFiltering:
    """Test filtering by word count ranges."""
    
    def test_filter_min_words(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Short", "one two")        # 2 words
        _create(tc, alice, "Long", "one two three four five")  # 5 words
        r = tc.get("/api/transcriptions?min_words=3", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "Long"
    
    def test_filter_max_words(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Short", "one two")        # 2 words
        _create(tc, alice, "Long", "one two three four five")  # 5 words
        r = tc.get("/api/transcriptions?max_words=3", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "Short"
    
    def test_filter_word_range(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "One", "a")               # 1 word
        _create(tc, alice, "Five", "a b c d e")       # 5 words
        _create(tc, alice, "Ten", "a b c d e f g h i j")  # 10 words
        r = tc.get("/api/transcriptions?min_words=3&max_words=7", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "Five"
    
    def test_min_greater_than_max_words_rejected(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions?min_words=100&max_words=50", headers=_auth(alice))
        assert r.status_code == 422


class TestCombinedFilters:
    """Test combining multiple filters."""
    
    def test_language_and_duration(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "EN Short", "content", "en", 10.0)
        _create(tc, alice, "EN Long", "content", "en", 100.0)
        _create(tc, alice, "HI Long", "content", "hi", 100.0)
        r = tc.get("/api/transcriptions?languages=en&min_duration=50", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "EN Long"
    
    def test_language_duration_and_sort(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "EN 10", "content", "en", 10.0)
        _create(tc, alice, "EN 50", "content", "en", 50.0)
        _create(tc, alice, "EN 100", "content", "en", 100.0)
        _create(tc, alice, "HI 100", "content", "hi", 100.0)
        r = tc.get("/api/transcriptions?languages=en&sort=duration_asc", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 3
        titles = [item["title"] for item in body["items"]]
        assert titles == ["EN 10", "EN 50", "EN 100"]
    
    def test_search_with_language_filter(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "EN Meeting", "standup discussion", "en")
        _create(tc, alice, "HI Meeting", "standup discussion", "hi")
        r = tc.get("/api/transcriptions?search=meeting&languages=en", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["language"] == "en"
    
    def test_all_filters_combined(self, env):
        tc, db, alice, _ = env
        _create(tc, alice, "Match", "one two three four five", "en", 50.0)
        _create(tc, alice, "No Lang", "one two three four five", "hi", 50.0)
        _create(tc, alice, "No Duration", "one two three four five", "en", 10.0)
        _create(tc, alice, "No Words", "one", "en", 50.0)
        r = tc.get(
            "/api/transcriptions?languages=en&min_duration=40&max_duration=60&min_words=3&max_words=10",
            headers=_auth(alice)
        )
        body = r.json()
        assert body["total"] == 1
        assert body["items"][0]["title"] == "Match"


class TestPaginationWithFilters:
    """Test that pagination works correctly with filters."""
    
    def test_pagination_maintains_filter_totals(self, env):
        tc, db, alice, _ = env
        for i in range(5):
            _create(tc, alice, f"EN {i}", "content", "en")
        for i in range(3):
            _create(tc, alice, f"HI {i}", "content", "hi")
        
        r = tc.get("/api/transcriptions?languages=en&page=1&page_size=3", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 5
        assert len(body["items"]) == 3
        assert body["total_pages"] == 2
    
    def test_large_page_size_with_filters(self, env):
        tc, db, alice, _ = env
        for i in range(50):
            _create(tc, alice, f"Doc {i}", "content", "en", 10.0 + i)
        
        r = tc.get("/api/transcriptions?min_duration=30&page_size=100", headers=_auth(alice))
        body = r.json()
        assert body["total"] == 30
        assert len(body["items"]) == 30


class TestUserIsolationWithFilters:
    """Ensure filters respect user ownership boundaries."""
    
    def test_language_filter_only_shows_own_transcriptions(self, env):
        tc, db, alice, bob = env
        _create(tc, alice, "Alice EN", "content", "en")
        _create(tc, bob, "Bob EN", "content", "en")
        
        r_alice = tc.get("/api/transcriptions?languages=en", headers=_auth(alice))
        r_bob = tc.get("/api/transcriptions?languages=en", headers=_auth(bob))
        
        assert r_alice.json()["total"] == 1
        assert r_alice.json()["items"][0]["title"] == "Alice EN"
        assert r_bob.json()["total"] == 1
        assert r_bob.json()["items"][0]["title"] == "Bob EN"
    
    def test_duration_filter_respects_ownership(self, env):
        tc, db, alice, bob = env
        _create(tc, alice, "Alice Long", "content", "en", 100.0)
        _create(tc, bob, "Bob Long", "content", "en", 100.0)
        
        r_alice = tc.get("/api/transcriptions?min_duration=50", headers=_auth(alice))
        assert r_alice.json()["total"] == 1
        assert r_alice.json()["items"][0]["title"] == "Alice Long"


class TestInvalidParameters:
    """Test validation of invalid query parameters."""
    
    def test_negative_page_rejected(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions?page=0", headers=_auth(alice))
        assert r.status_code == 422
    
    def test_negative_page_size_rejected(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions?page_size=0", headers=_auth(alice))
        assert r.status_code == 422
    
    def test_page_size_over_100_rejected(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions?page_size=101", headers=_auth(alice))
        assert r.status_code == 422
    
    def test_negative_duration_rejected(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions?min_duration=-10", headers=_auth(alice))
        assert r.status_code == 422
    
    def test_negative_words_rejected(self, env):
        tc, db, alice, _ = env
        r = tc.get("/api/transcriptions?min_words=-5", headers=_auth(alice))
        assert r.status_code == 422
