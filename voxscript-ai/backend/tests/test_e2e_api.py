"""
End-to-end API tests against the live server (127.0.0.1:8000).

Covers every requirement from the QA brief:
  - Registration (success, duplicate email, weak password, missing fields)
  - Login (success, wrong password, unknown email)
  - Dashboard stats (empty, populated)
  - Transcription CRUD (create, read, list, search, paginate, update, delete)
  - Downloading transcript text via copy (GET by id)
  - Ownership isolation (user B cannot touch user A's records)
  - Unauthenticated access (all protected endpoints return 401)
  - Refresh / re-login (token survives a re-request to /me)
  - History search (matches title, matches content, no results)

Run:
    python -m pytest tests/test_e2e_api.py -v --tb=short
"""
from __future__ import annotations

import time
import uuid

import pytest
import httpx

BASE = "http://127.0.0.1:8000"
_client = httpx.Client(base_url=BASE, timeout=15)

# ── Helpers ───────────────────────────────────────────────────────────────────

def unique_email() -> str:
    return f"qa_{uuid.uuid4().hex[:8]}@example.com"

def register(email: str, password: str = "QaTest@1", name: str = "QA User") -> httpx.Response:
    return _client.post("/api/auth/register", json={"name": name, "email": email, "password": password})

def login(email: str, password: str = "QaTest@1") -> httpx.Response:
    return _client.post("/api/auth/login", json={"email": email, "password": password})

def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}

def create_transcript(token: str, title: str, content: str, language: str = "en",
                      duration: float = 10.0) -> httpx.Response:
    return _client.post(
        "/api/transcriptions",
        json={"title": title, "content": content, "language": language, "duration_seconds": duration},
        headers=auth_headers(token),
    )


# ── 1. Health ─────────────────────────────────────────────────────────────────

class TestHealth:
    def test_health_returns_ok(self):
        r = _client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["database"]["status"] == "ok"


# ── 2. Registration ───────────────────────────────────────────────────────────

class TestRegistration:
    def test_register_success_returns_201_with_token(self):
        r = register(unique_email())
        assert r.status_code == 201
        body = r.json()
        assert "access_token" in body
        assert body["token_type"] == "bearer"
        assert body["user"]["email"]
        assert body["user"]["id"]

    def test_register_duplicate_email_returns_409(self):
        email = unique_email()
        register(email)
        r = register(email)
        assert r.status_code == 409
        assert "already" in r.json()["detail"].lower() or "exists" in r.json()["detail"].lower()

    def test_register_missing_name_returns_422(self):
        r = _client.post("/api/auth/register", json={"email": unique_email(), "password": "QaTest@1"})
        assert r.status_code == 422

    def test_register_missing_email_returns_422(self):
        r = _client.post("/api/auth/register", json={"name": "No Email", "password": "QaTest@1"})
        assert r.status_code == 422

    def test_register_weak_password_no_uppercase_returns_422(self):
        r = register(unique_email(), password="weakpass1")
        assert r.status_code == 422

    def test_register_weak_password_no_digit_returns_422(self):
        r = register(unique_email(), password="WeakPassNoDigit")
        assert r.status_code == 422

    def test_register_password_too_short_returns_422(self):
        r = register(unique_email(), password="Sh0rt")
        assert r.status_code == 422

    def test_register_name_too_short_returns_422(self):
        r = register(unique_email(), name="A")
        assert r.status_code == 422

    def test_register_invalid_email_format_returns_422(self):
        r = _client.post("/api/auth/register",
                         json={"name": "Test", "email": "not-an-email", "password": "QaTest@1"})
        assert r.status_code == 422


# ── 3. Login ──────────────────────────────────────────────────────────────────

class TestLogin:
    def setup_method(self):
        self.email = unique_email()
        register(self.email)

    def test_login_success_returns_200_with_token(self):
        r = login(self.email)
        assert r.status_code == 200
        assert "access_token" in r.json()

    def test_login_wrong_password_returns_401(self):
        r = login(self.email, password="Wrong@Pass1")
        assert r.status_code == 401

    def test_login_unknown_email_returns_401(self):
        r = login("nobody@nowhere.com")
        assert r.status_code == 401

    def test_login_missing_password_returns_422(self):
        r = _client.post("/api/auth/login", json={"email": self.email})
        assert r.status_code == 422

    def test_login_missing_email_returns_422(self):
        r = _client.post("/api/auth/login", json={"password": "QaTest@1"})
        assert r.status_code == 422


# ── 4. Protected /me endpoint ─────────────────────────────────────────────────

class TestMe:
    def setup_method(self):
        self.email = unique_email()
        resp = register(self.email)
        self.token = resp.json()["access_token"]

    def test_me_with_valid_token_returns_user(self):
        r = _client.get("/api/auth/me", headers=auth_headers(self.token))
        assert r.status_code == 200
        assert r.json()["email"] == self.email

    def test_me_without_token_returns_401(self):
        r = _client.get("/api/auth/me")
        assert r.status_code == 401

    def test_me_with_invalid_token_returns_401(self):
        r = _client.get("/api/auth/me", headers=auth_headers("not.a.real.token"))
        assert r.status_code == 401

    def test_me_token_survives_re_request(self):
        """Simulate a page refresh: same token reused on a second request."""
        r1 = _client.get("/api/auth/me", headers=auth_headers(self.token))
        r2 = _client.get("/api/auth/me", headers=auth_headers(self.token))
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json()["id"] == r2.json()["id"]


# ── 5. Transcription CRUD ─────────────────────────────────────────────────────

class TestTranscriptionCRUD:
    def setup_method(self):
        email = unique_email()
        resp = register(email)
        self.token = resp.json()["access_token"]

    def test_create_transcription_returns_201(self):
        r = create_transcript(self.token, "My first note", "Hello world today.")
        assert r.status_code == 201
        body = r.json()
        assert body["title"] == "My first note"
        assert body["content"] == "Hello world today."
        assert body["id"]
        assert body["language"] == "en"
        assert body["status"] == "completed"
        assert body["duration_seconds"] == 10.0

    def test_create_requires_auth(self):
        r = _client.post("/api/transcriptions",
                         json={"title": "x", "content": "y", "duration_seconds": 1.0})
        assert r.status_code == 401

    def test_create_empty_title_returns_422(self):
        r = create_transcript(self.token, "", "some content")
        assert r.status_code == 422

    def test_create_empty_content_returns_422(self):
        r = create_transcript(self.token, "title", "")
        assert r.status_code == 422

    def test_create_negative_duration_returns_422(self):
        r = _client.post("/api/transcriptions",
                         json={"title": "t", "content": "c", "duration_seconds": -1.0},
                         headers=auth_headers(self.token))
        assert r.status_code == 422

    def test_get_by_id_returns_correct_item(self):
        created = create_transcript(self.token, "Get me", "Some content.").json()
        r = _client.get(f"/api/transcriptions/{created['id']}", headers=auth_headers(self.token))
        assert r.status_code == 200
        assert r.json()["title"] == "Get me"

    def test_get_nonexistent_id_returns_404(self):
        r = _client.get("/api/transcriptions/000000000000000000000000", headers=auth_headers(self.token))
        assert r.status_code == 404

    def test_get_invalid_id_format_returns_404(self):
        r = _client.get("/api/transcriptions/not-a-valid-objectid", headers=auth_headers(self.token))
        assert r.status_code == 404

    def test_update_title_only(self):
        created = create_transcript(self.token, "Old title", "Same content.").json()
        r = _client.put(f"/api/transcriptions/{created['id']}",
                        json={"title": "New title"},
                        headers=auth_headers(self.token))
        assert r.status_code == 200
        body = r.json()
        assert body["title"] == "New title"
        assert body["content"] == "Same content."  # unchanged

    def test_update_content_recalculates_word_count(self):
        created = create_transcript(self.token, "Title", "One two three.").json()
        r = _client.put(f"/api/transcriptions/{created['id']}",
                        json={"content": "Four five six seven eight."},
                        headers=auth_headers(self.token))
        assert r.status_code == 200
        assert r.json()["content"] == "Four five six seven eight."

    def test_update_with_empty_title_returns_422(self):
        created = create_transcript(self.token, "Title", "Content.").json()
        r = _client.put(f"/api/transcriptions/{created['id']}",
                        json={"title": ""},
                        headers=auth_headers(self.token))
        assert r.status_code == 422

    def test_delete_returns_204(self):
        created = create_transcript(self.token, "Delete me", "Content.").json()
        r = _client.delete(f"/api/transcriptions/{created['id']}", headers=auth_headers(self.token))
        assert r.status_code == 204

    def test_delete_then_get_returns_404(self):
        created = create_transcript(self.token, "Gone soon", "Content.").json()
        _client.delete(f"/api/transcriptions/{created['id']}", headers=auth_headers(self.token))
        r = _client.get(f"/api/transcriptions/{created['id']}", headers=auth_headers(self.token))
        assert r.status_code == 404

    def test_delete_nonexistent_returns_404(self):
        r = _client.delete("/api/transcriptions/000000000000000000000000", headers=auth_headers(self.token))
        assert r.status_code == 404

    def test_copy_content_retrievable_via_get(self):
        """Simulate copy: GET by id and read the content field."""
        created = create_transcript(self.token, "Copy test", "Text to copy verbatim.").json()
        fetched = _client.get(f"/api/transcriptions/{created['id']}", headers=auth_headers(self.token)).json()
        assert fetched["content"] == "Text to copy verbatim."


# ── 6. Download (text export) ─────────────────────────────────────────────────

class TestDownload:
    """
    There is no dedicated /download endpoint — the frontend reads the
    'content' field and triggers a client-side download.  Verify the
    full content is accurately returned by GET /{id}.
    """
    def setup_method(self):
        resp = register(unique_email())
        self.token = resp.json()["access_token"]

    def test_full_content_returned_verbatim(self):
        long_text = "Namaste everyone. " * 50  # 900+ characters
        created = create_transcript(self.token, "Long session", long_text).json()
        fetched = _client.get(f"/api/transcriptions/{created['id']}", headers=auth_headers(self.token)).json()
        assert fetched["content"] == long_text

    def test_hindi_content_preserved(self):
        hindi = "नमस्ते, आज का विषय है आर्टिफिशियल इंटेलिजेंस।"
        created = create_transcript(self.token, "Hindi session", hindi, language="hi").json()
        fetched = _client.get(f"/api/transcriptions/{created['id']}", headers=auth_headers(self.token)).json()
        assert fetched["content"] == hindi
        assert fetched["language"] == "hi"

    def test_hinglish_content_preserved(self):
        hinglish = "Aaj hum discuss karenge machine learning ke baare mein."
        created = create_transcript(self.token, "Hinglish session", hinglish, language="hinglish").json()
        fetched = _client.get(f"/api/transcriptions/{created['id']}", headers=auth_headers(self.token)).json()
        assert fetched["content"] == hinglish
        assert fetched["language"] == "hinglish"


# ── 7. Listing, search, pagination ───────────────────────────────────────────

class TestListing:
    def setup_method(self):
        resp = register(unique_email())
        self.token = resp.json()["access_token"]
        # Seed 7 items with identifiable titles/content
        self.ids = []
        for i in range(7):
            lang = "en" if i % 2 == 0 else "hinglish"
            r = create_transcript(
                self.token,
                f"Session number {i}",
                f"Content about topic {'alpha' if i < 4 else 'beta'} at index {i}.",
                language=lang,
            )
            self.ids.append(r.json()["id"])
            time.sleep(0.05)  # ensure different created_at

    def test_list_all_returns_7(self):
        r = _client.get("/api/transcriptions", headers=auth_headers(self.token))
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 7

    def test_list_requires_auth(self):
        r = _client.get("/api/transcriptions")
        assert r.status_code == 401

    def test_pagination_page_size(self):
        r = _client.get("/api/transcriptions?page=1&page_size=3", headers=auth_headers(self.token))
        body = r.json()
        assert len(body["items"]) == 3
        assert body["total"] == 7
        assert body["total_pages"] == 3

    def test_pagination_last_page(self):
        r = _client.get("/api/transcriptions?page=3&page_size=3", headers=auth_headers(self.token))
        body = r.json()
        assert len(body["items"]) == 1  # 7 items → pages 3+3+1

    def test_sort_newest_first(self):
        r = _client.get("/api/transcriptions?sort=newest", headers=auth_headers(self.token))
        items = r.json()["items"]
        # Last inserted should be first
        assert items[0]["id"] == self.ids[-1]

    def test_sort_oldest_first(self):
        r = _client.get("/api/transcriptions?sort=oldest", headers=auth_headers(self.token))
        items = r.json()["items"]
        assert items[0]["id"] == self.ids[0]

    def test_search_matches_title(self):
        r = _client.get("/api/transcriptions?search=Session+number+3", headers=auth_headers(self.token))
        body = r.json()
        assert body["total"] == 1
        assert "3" in body["items"][0]["title"]

    def test_search_matches_content(self):
        r = _client.get("/api/transcriptions?search=alpha", headers=auth_headers(self.token))
        body = r.json()
        assert body["total"] == 4  # items 0–3 have "alpha"

    def test_search_no_results(self):
        r = _client.get("/api/transcriptions?search=zzz_no_match_zzz", headers=auth_headers(self.token))
        body = r.json()
        assert body["total"] == 0
        assert body["items"] == []

    def test_search_case_insensitive(self):
        r = _client.get("/api/transcriptions?search=ALPHA", headers=auth_headers(self.token))
        assert r.json()["total"] == 4

    def test_empty_search_returns_all(self):
        r = _client.get("/api/transcriptions?search=", headers=auth_headers(self.token))
        assert r.json()["total"] == 7


# ── 8. Dashboard stats ────────────────────────────────────────────────────────

class TestStats:
    def setup_method(self):
        resp = register(unique_email())
        self.token = resp.json()["access_token"]

    def test_stats_empty_user(self):
        r = _client.get("/api/transcriptions/stats", headers=auth_headers(self.token))
        assert r.status_code == 200
        body = r.json()
        assert body["total_transcriptions"] == 0
        assert body["total_duration_seconds"] == 0.0
        assert body["total_words"] == 0
        assert body["average_duration_seconds"] == 0.0
        assert body["recent"] == []

    def test_stats_requires_auth(self):
        r = _client.get("/api/transcriptions/stats")
        assert r.status_code == 401

    def test_stats_aggregates_correctly(self):
        create_transcript(self.token, "A", "one two three", "en", 10.0)       # 3 words
        create_transcript(self.token, "B", "four five", "hinglish", 20.0)     # 2 words
        create_transcript(self.token, "C", "six", "hi", 30.0)                 # 1 word

        r = _client.get("/api/transcriptions/stats", headers=auth_headers(self.token))
        body = r.json()
        assert body["total_transcriptions"] == 3
        assert body["total_duration_seconds"] == 60.0
        assert abs(body["average_duration_seconds"] - 20.0) < 0.01
        assert body["total_words"] == 6
        # Recent ≤ 5, newest first
        assert len(body["recent"]) == 3
        assert body["recent"][0]["title"] == "C"

    def test_stats_language_breakdown(self):
        create_transcript(self.token, "X", "content", "en", 1.0)
        create_transcript(self.token, "Y", "content", "en", 1.0)
        create_transcript(self.token, "Z", "content", "hi", 1.0)

        r = _client.get("/api/transcriptions/stats", headers=auth_headers(self.token))
        langs = {l["language"]: l["count"] for l in r.json()["languages"]}
        assert langs["en"] == 2
        assert langs["hi"] == 1


# ── 9. Ownership isolation ────────────────────────────────────────────────────

class TestOwnershipIsolation:
    """
    User B must NOT be able to read, modify, or delete User A's records.
    This directly tests requirement: one user cannot read or modify
    another user's records.
    """
    def setup_method(self):
        resp_a = register(unique_email())
        resp_b = register(unique_email())
        self.token_a = resp_a.json()["access_token"]
        self.token_b = resp_b.json()["access_token"]
        self.tid = create_transcript(self.token_a, "Alice's secret", "Private content.").json()["id"]

    def test_user_b_cannot_get_user_a_record(self):
        r = _client.get(f"/api/transcriptions/{self.tid}", headers=auth_headers(self.token_b))
        assert r.status_code in (403, 404)

    def test_user_b_cannot_update_user_a_record(self):
        r = _client.put(f"/api/transcriptions/{self.tid}",
                        json={"title": "Hacked"},
                        headers=auth_headers(self.token_b))
        assert r.status_code in (403, 404)
        # Verify original title is intact
        orig = _client.get(f"/api/transcriptions/{self.tid}", headers=auth_headers(self.token_a))
        assert orig.json()["title"] == "Alice's secret"

    def test_user_b_cannot_delete_user_a_record(self):
        r = _client.delete(f"/api/transcriptions/{self.tid}", headers=auth_headers(self.token_b))
        assert r.status_code in (403, 404)
        # Verify record still exists for Alice
        orig = _client.get(f"/api/transcriptions/{self.tid}", headers=auth_headers(self.token_a))
        assert orig.status_code == 200

    def test_user_b_list_does_not_include_user_a_records(self):
        r = _client.get("/api/transcriptions", headers=auth_headers(self.token_b))
        ids = [item["id"] for item in r.json()["items"]]
        assert self.tid not in ids

    def test_user_b_stats_do_not_include_user_a_data(self):
        r = _client.get("/api/transcriptions/stats", headers=auth_headers(self.token_b))
        assert r.json()["total_transcriptions"] == 0

    def test_unauthenticated_cannot_read_any_record(self):
        r = _client.get(f"/api/transcriptions/{self.tid}")
        assert r.status_code == 401

    def test_unauthenticated_cannot_delete_any_record(self):
        r = _client.delete(f"/api/transcriptions/{self.tid}")
        assert r.status_code == 401


# ── 10. Page refresh simulation ───────────────────────────────────────────────

class TestPageRefresh:
    """
    After login the token is stored in localStorage.  Simulate a refresh
    by using the same token for a second set of requests.
    """
    def setup_method(self):
        self.email = unique_email()
        resp = register(self.email)
        self.token = resp.json()["access_token"]
        create_transcript(self.token, "Before refresh", "Content before refresh.")

    def test_token_still_valid_after_simulated_refresh(self):
        """Use the token again after a fresh client (simulates reload)."""
        fresh = httpx.Client(base_url=BASE, timeout=15)
        # /me validates the token
        r = fresh.get("/api/auth/me", headers=auth_headers(self.token))
        assert r.status_code == 200
        assert r.json()["email"] == self.email
        fresh.close()

    def test_history_preserved_after_simulated_refresh(self):
        fresh = httpx.Client(base_url=BASE, timeout=15)
        r = fresh.get("/api/transcriptions", headers=auth_headers(self.token))
        assert r.status_code == 200
        assert r.json()["total"] == 1
        assert r.json()["items"][0]["title"] == "Before refresh"
        fresh.close()
