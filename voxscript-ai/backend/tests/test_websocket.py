"""
WebSocket + AI provider tests.

Strategy
────────
- MockSpeechToTextProvider replaces GeminiLiveProvider (patched via
  app.websocket.handler._build_provider).
- Starlette's synchronous TestClient handles WebSocket connections.
- _ws_client_ctx() is a @contextmanager that:
    * sets FastAPI dependency overrides
    * patches connect_db/close_db so the lifespan never touches real MongoDB
    * pre-sets app.database._database to the in-memory mongomock instance
    * yields a live TestClient inside a `with TestClient(app) as tc:` block
  This keeps all patches active for the full duration of the WS session.
"""
from __future__ import annotations

import asyncio
import struct
from contextlib import contextmanager
from typing import AsyncIterator, List, Optional
from unittest.mock import AsyncMock
from unittest.mock import patch as _patch

import pytest
from mongomock_motor import AsyncMongoMockClient
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import app.database as _db_module
from app.ai.base import SpeechToTextProvider, TranscriptEvent, TranscriptEventType
from app.core.dependencies import get_auth_service, get_db, get_user_repository
from app.repositories.user_repository import MongoUserRepository
from app.services.auth_service import AuthService
from app.utils.audio import (
    chunk_pcm,
    compute_rms_level,
    normalize_to_linear16,
    pcm_resample,
)
from main import app

pytestmark = pytest.mark.asyncio


# ══════════════════════════════════════════════════════════════════════════════
# Mock provider
# ══════════════════════════════════════════════════════════════════════════════

class MockSpeechToTextProvider(SpeechToTextProvider):
    def __init__(
        self,
        events: Optional[List[TranscriptEvent]] = None,
        connect_raises: Optional[Exception] = None,
        block_after_events: bool = False,
    ) -> None:
        self.events: List[TranscriptEvent] = events or []
        self.connect_raises = connect_raises
        self.block_after_events = block_after_events
        self.connected = False
        self.closed = False
        self.audio_chunks: List[bytes] = []
        self._first_audio = asyncio.Event()

    async def connect(self) -> None:
        if self.connect_raises:
            raise self.connect_raises
        self.connected = True

    async def send_audio(self, audio_bytes: bytes) -> None:
        self.audio_chunks.append(audio_bytes)
        self._first_audio.set()

    async def receive_transcription(self) -> AsyncIterator[TranscriptEvent]:
        # Wait for first audio before yielding events
        try:
            await asyncio.wait_for(self._first_audio.wait(), timeout=5.0)
        except asyncio.TimeoutError:
            pass

        # Yield all configured events
        for event in self.events:
            yield event
            await asyncio.sleep(0.01)  # Small delay to allow message delivery

        # Optionally block indefinitely (mimics real provider, used in session tests)
        if self.block_after_events:
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                pass

    async def close(self) -> None:
        self.closed = True


# ══════════════════════════════════════════════════════════════════════════════
# Shared helpers
# ══════════════════════════════════════════════════════════════════════════════

def _make_pcm(duration_ms: int = 100, sample_rate: int = 16000) -> bytes:
    num_samples = sample_rate * duration_ms // 1000
    return struct.pack(f"<{num_samples}h", *([0] * num_samples))


@contextmanager
def _ws_client_ctx(mock_db):
    """
    Context manager that yields a live Starlette TestClient backed by an
    in-memory MongoDB mock.  Lifespan connect_db / close_db are patched so
    no real network call is made during TestClient startup/shutdown.
    """
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_user_repository] = lambda: MongoUserRepository(mock_db)
    app.dependency_overrides[get_auth_service] = lambda: AuthService(MongoUserRepository(mock_db))
    # Pre-set _database so get_database() works without lifespan
    _db_module._database = mock_db

    try:
        with _patch("main.connect_db", new_callable=AsyncMock), \
             _patch("main.close_db",   new_callable=AsyncMock):
            with TestClient(app, raise_server_exceptions=False) as tc:
                yield tc
    finally:
        app.dependency_overrides.clear()


def _register_and_login(mock_db) -> str:
    """Synchronously register a test user and return their JWT."""
    loop = asyncio.new_event_loop()
    try:
        async def _run():
            from app.schemas.auth import LoginRequest, RegisterRequest
            repo = MongoUserRepository(mock_db)
            svc = AuthService(repo)
            await svc.register(
                RegisterRequest(
                    name="WS Tester",
                    email="ws@example.com",
                    password="WsTest@1",
                )
            )
            result = await svc.login(
                LoginRequest(email="ws@example.com", password="WsTest@1")
            )
            return result.access_token
        return loop.run_until_complete(_run())
    finally:
        loop.close()


# ══════════════════════════════════════════════════════════════════════════════
# Audio utility unit tests  (synchronous)
# ══════════════════════════════════════════════════════════════════════════════

class TestAudioUtils:

    def test_normalize_identity(self):
        pcm = _make_pcm(100)
        assert normalize_to_linear16(pcm, source_sample_rate=16000, source_channels=1) == pcm

    def test_normalize_resample_from_44100(self):
        pcm_44k = _make_pcm(100, sample_rate=44100)   # 4410 samples → 8820 bytes
        result = normalize_to_linear16(pcm_44k, source_sample_rate=44100)
        # 100 ms @ 16 kHz = 1600 samples = 3200 bytes; ±15%
        assert 2720 <= len(result) <= 3680, f"Expected ~3200 bytes, got {len(result)}"

    def test_normalize_stereo_to_mono(self):
        num_samples = 3200
        stereo = struct.pack(f"<{num_samples * 2}h", *([100, -100] * num_samples))
        result = normalize_to_linear16(stereo, source_sample_rate=16000, source_channels=2)
        assert len(result) == num_samples * 2

    def test_chunk_pcm_even(self):
        pcm = _make_pcm(100)
        chunks = chunk_pcm(pcm, chunk_size=len(pcm))
        assert len(chunks) == 1 and chunks[0] == pcm

    def test_chunk_pcm_splits(self):
        pcm = _make_pcm(200)
        half = len(pcm) // 2
        chunks = chunk_pcm(pcm, chunk_size=half)
        assert len(chunks) == 2
        assert len(chunks[0]) == half and len(chunks[1]) == half

    def test_chunk_pcm_remainder(self):
        data = b"\x00" * 7000
        chunks = chunk_pcm(data, chunk_size=6400)
        assert len(chunks) == 2 and len(chunks[-1]) == 600

    def test_rms_level_silence(self):
        assert compute_rms_level(_make_pcm(100)) == 0.0

    def test_rms_level_full_scale(self):
        pcm = struct.pack("<3200h", *([32767] * 3200))
        assert 0.99 <= compute_rms_level(pcm) <= 1.0

    def test_rms_level_empty(self):
        assert compute_rms_level(b"") == 0.0

    def test_pcm_resample_identity(self):
        pcm = _make_pcm(100)
        assert pcm_resample(pcm, 16000, 16000) == pcm


# ══════════════════════════════════════════════════════════════════════════════
# WebSocket authentication tests
# ══════════════════════════════════════════════════════════════════════════════

class TestWebSocketAuth:

    async def test_connect_without_token_closes_4001(self):
        mongo = AsyncMongoMockClient()
        db = mongo["voxscript_test"]
        with _ws_client_ctx(db) as tc:
            with pytest.raises(WebSocketDisconnect) as exc_info:
                with tc.websocket_connect("/ws/transcribe") as ws:
                    ws.receive_json()
        assert exc_info.value.code == 4001
        mongo.close()

    async def test_connect_with_invalid_token_closes_4001(self):
        mongo = AsyncMongoMockClient()
        db = mongo["voxscript_test"]
        with _ws_client_ctx(db) as tc:
            with pytest.raises(WebSocketDisconnect) as exc_info:
                with tc.websocket_connect("/ws/transcribe?token=not.a.real.jwt") as ws:
                    ws.receive_json()
        assert exc_info.value.code == 4001
        mongo.close()


# ══════════════════════════════════════════════════════════════════════════════
# WebSocket session flow tests
# ══════════════════════════════════════════════════════════════════════════════

class TestWebSocketSession:

    @pytest.fixture(autouse=True)
    def setup_db(self):
        self._mongo = AsyncMongoMockClient()
        self.db = self._mongo["voxscript_test"]
        self.token = _register_and_login(self.db)
        yield
        self._mongo.close()

    def _collect_until(self, ws, stop_type: str, limit: int = 30) -> list:
        msgs = []
        for _ in range(limit):
            try:
                msg = ws.receive_json()
                msgs.append(msg)
                if msg.get("type") == stop_type:
                    break
            except Exception:
                break
        return msgs

    def test_full_session_partial_then_final(self):
        events = [
            TranscriptEvent(type=TranscriptEventType.PARTIAL, text="Hello"),
            TranscriptEvent(type=TranscriptEventType.FINAL, text="Hello everyone."),
        ]
        mock_provider = MockSpeechToTextProvider(events=events)
        with _patch("app.websocket.handler._build_provider", return_value=mock_provider):
            with _ws_client_ctx(self.db) as tc:
                with tc.websocket_connect(f"/ws/transcribe?token={self.token}") as ws:
                    assert ws.receive_json()["type"] == "connected"
                    assert ws.receive_json()["type"] == "provider_ready"
                    
                    # Send audio
                    ws.send_bytes(_make_pcm(100))
                    
                    # Collect transcript messages (but not session_end yet)
                    # Wait for audio_level + both transcript events
                    msgs = []
                    for _ in range(10):
                        try:
                            msg = ws.receive_json()
                            msgs.append(msg)
                            # Stop collecting after we get both transcripts
                            if len([m for m in msgs if m.get("type") == "transcript"]) >= 2:
                                break
                        except Exception:
                            break
                    
                    # Now send stop
                    ws.send_json({"type": "stop"})
                    
                    # Collect session_end
                    try:
                        final_msg = ws.receive_json()
                        if final_msg.get("type") == "session_end":
                            msgs.append(final_msg)
                    except Exception:
                        pass

        types = [m["type"] for m in msgs]
        texts = [m.get("text", "") for m in msgs if m.get("type") == "transcript"]
        assert "transcript" in types
        assert any(t for t in texts)
        assert mock_provider.connected and mock_provider.closed

    def test_ping_pong(self):
        with _patch("app.websocket.handler._build_provider",
                    return_value=MockSpeechToTextProvider(events=[])):
            with _ws_client_ctx(self.db) as tc:
                with tc.websocket_connect(f"/ws/transcribe?token={self.token}") as ws:
                    ws.receive_json()  # connected
                    ws.receive_json()  # provider_ready
                    ws.send_json({"type": "ping"})
                    assert ws.receive_json()["type"] == "pong"
                    ws.send_json({"type": "stop"})

    def test_provider_connect_failure_sends_error(self):
        failing = MockSpeechToTextProvider(
            connect_raises=RuntimeError("Gemini unavailable")
        )
        with _patch("app.websocket.handler._build_provider", return_value=failing):
            with _ws_client_ctx(self.db) as tc:
                with tc.websocket_connect(f"/ws/transcribe?token={self.token}") as ws:
                    ws.receive_json()  # connected
                    msg = ws.receive_json()
                    assert msg["type"] == "error"
                    assert "unavailable" in msg["message"].lower()

    def test_mic_denied_sends_error_message(self):
        with _patch("app.websocket.handler._build_provider",
                    return_value=MockSpeechToTextProvider(events=[])):
            with _ws_client_ctx(self.db) as tc:
                with tc.websocket_connect(f"/ws/transcribe?token={self.token}") as ws:
                    ws.receive_json()  # connected
                    ws.receive_json()  # provider_ready
                    ws.send_json({"type": "error", "code": "mic_denied"})
                    msgs = self._collect_until(ws, "error", limit=5)
                    assert any(m["type"] == "error" for m in msgs)

    def test_session_persists_transcription_to_db(self):
        events = [
            TranscriptEvent(type=TranscriptEventType.FINAL, text="Namaste duniya"),
        ]
        mock_provider = MockSpeechToTextProvider(events=events)
        with _patch("app.websocket.handler._build_provider", return_value=mock_provider):
            with _ws_client_ctx(self.db) as tc:
                with tc.websocket_connect(
                    f"/ws/transcribe?token={self.token}&language=hinglish"
                ) as ws:
                    ws.receive_json()  # connected
                    ws.receive_json()  # provider_ready
                    ws.send_bytes(_make_pcm(100))
                    msgs = []
                    for _ in range(10):
                        try:
                            msg = ws.receive_json()
                            msgs.append(msg)
                            if len([m for m in msgs
                                    if m.get("type") == "transcript"]) >= 1:
                                break
                        except Exception:
                            break
                    ws.send_json({"type": "stop"})
                    end = ws.receive_json()
                    assert end["type"] == "session_end"
                    assert end["transcription_id"] is not None
                    assert "Namaste" in end["full_text"]

        # Verify the record landed in the transcriptions collection
        loop = asyncio.new_event_loop()
        try:
            docs = loop.run_until_complete(
                self.db["transcriptions"].find().to_list(length=10)
            )
        finally:
            loop.close()
        assert len(docs) == 1
        assert docs[0]["content"] == "Namaste duniya"
        assert docs[0]["language"] == "hinglish"
        assert docs[0]["title"]

    def test_empty_session_persists_nothing(self):
        with _patch("app.websocket.handler._build_provider",
                    return_value=MockSpeechToTextProvider(events=[])):
            with _ws_client_ctx(self.db) as tc:
                with tc.websocket_connect(f"/ws/transcribe?token={self.token}") as ws:
                    ws.receive_json()  # connected
                    ws.receive_json()  # provider_ready
                    ws.send_bytes(_make_pcm(100))
                    ws.receive_json()  # audio_level
                    ws.send_json({"type": "stop"})
                    end = ws.receive_json()
                    assert end["type"] == "session_end"
                    assert end["full_text"] == ""
                    assert end["transcription_id"] is None

        loop = asyncio.new_event_loop()
        try:
            docs = loop.run_until_complete(
                self.db["transcriptions"].find().to_list(length=10)
            )
        finally:
            loop.close()
        assert docs == []

    def test_session_end_full_text_joins_finals(self):
        events = [
            TranscriptEvent(type=TranscriptEventType.FINAL, text="Namaste,"),
            TranscriptEvent(type=TranscriptEventType.FINAL, text="aaj hum discuss karenge."),
        ]
        mock_provider = MockSpeechToTextProvider(events=events)
        with _patch("app.websocket.handler._build_provider", return_value=mock_provider):
            with _ws_client_ctx(self.db) as tc:
                with tc.websocket_connect(f"/ws/transcribe?token={self.token}") as ws:
                    ws.receive_json()  # connected
                    ws.receive_json()  # provider_ready
                    
                    # Send audio
                    ws.send_bytes(_make_pcm(100))
                    
                    # Collect transcript messages
                    msgs = []
                    for _ in range(10):
                        try:
                            msg = ws.receive_json()
                            msgs.append(msg)
                            if len([m for m in msgs if m.get("type") == "transcript"]) >= 2:
                                break
                        except Exception:
                            break
                    
                    # Send stop
                    ws.send_json({"type": "stop"})
                    
                    # Collect session_end
                    try:
                        final_msg = ws.receive_json()
                        if final_msg.get("type") == "session_end":
                            msgs.append(final_msg)
                    except Exception:
                        pass

        # Verify session_end contains joined text
        session_end = next((m for m in msgs if m["type"] == "session_end"), None)
        assert session_end is not None
        assert "Namaste" in session_end["full_text"]
        assert "discuss karenge" in session_end["full_text"]


# ══════════════════════════════════════════════════════════════════════════════
# MockProvider interface compliance tests
# ══════════════════════════════════════════════════════════════════════════════

class TestMockProviderCompliance:

    async def test_is_instance_of_base(self):
        assert isinstance(MockSpeechToTextProvider(), SpeechToTextProvider)

    async def test_context_manager(self):
        mock = MockSpeechToTextProvider()
        async with mock:
            assert mock.connected
        assert mock.closed

    async def test_send_audio_records_chunks(self):
        mock = MockSpeechToTextProvider()
        await mock.connect()
        await mock.send_audio(b"\x00" * 100)
        await mock.send_audio(b"\xff" * 100)
        assert len(mock.audio_chunks) == 2

    async def test_receive_emits_configured_events(self):
        events = [
            TranscriptEvent(type=TranscriptEventType.PARTIAL, text="Hi"),
            TranscriptEvent(type=TranscriptEventType.FINAL, text="Hi there."),
        ]
        mock = MockSpeechToTextProvider(events=events)
        await mock.connect()
        mock._first_audio.set()
        collected = []
        async for ev in mock.receive_transcription():
            collected.append(ev)
        assert len(collected) == 2
        assert collected[0].type == TranscriptEventType.PARTIAL
        assert collected[1].text == "Hi there."


# ══════════════════════════════════════════════════════════════════════════════
# WhisperProvider stub tests
# ══════════════════════════════════════════════════════════════════════════════

class TestWhisperProviderStub:

    async def test_connect_raises_not_implemented(self):
        from app.ai.whisper_provider import WhisperProvider
        with pytest.raises(NotImplementedError):
            await WhisperProvider().connect()

    async def test_send_audio_raises_not_implemented(self):
        from app.ai.whisper_provider import WhisperProvider
        with pytest.raises(NotImplementedError):
            await WhisperProvider().send_audio(b"\x00")

    async def test_close_raises_not_implemented(self):
        from app.ai.whisper_provider import WhisperProvider
        with pytest.raises(NotImplementedError):
            await WhisperProvider().close()

    async def test_is_instance_of_base(self):
        from app.ai.whisper_provider import WhisperProvider
        assert isinstance(WhisperProvider(), SpeechToTextProvider)
