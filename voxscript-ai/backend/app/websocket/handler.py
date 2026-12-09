"""
WebSocket transcription handler.

Endpoint: WS /ws/transcribe?token=<JWT>

Full session lifecycle
──────────────────────
1.  Client connects with ?token=<JWT> in the query string.
2.  Handler validates the JWT, looks up the user, registers the session.
3.  Handler sends {"type": "connected", "session_id": "..."}.
4.  Client sends binary frames (raw 16-bit LE PCM @ 16 kHz, mono).
5.  Handler forwards chunks to GeminiLiveProvider.
6.  Gemini returns PARTIAL / FINAL transcript events.
7.  Handler relays them to the client as JSON:
      {"type": "transcript", "event": "partial", "text": "..."}
      {"type": "transcript", "event": "final",   "text": "..."}
8.  Client sends {"type": "stop"} JSON frame OR closes the connection.
9.  Handler closes Gemini session, sends {"type": "session_end"}, cleans up.

Error handling
──────────────
- Missing / invalid JWT          → close(4001, "Unauthorized")
- Gemini API key not configured  → close(4002, "AI provider not configured")
- Gemini connection failure      → close(4003, "AI provider unavailable")
- Microphone permission denied   → client sends {"type":"error","code":"mic_denied"}
                                   → handler logs and closes cleanly
- Network disconnect / client gone → WebSocketDisconnect caught, cleanup runs

Message protocol (client → server)
────────────────────────────────────
  Binary frame       : raw PCM audio chunk
  {"type":"stop"}    : stop recording, finalize session
  {"type":"ping"}    : keepalive (server replies {"type":"pong"})
  {"type":"error", "code": "mic_denied"|"..."}  : client-side error

Message protocol (server → client)
────────────────────────────────────
  {"type":"connected",    "session_id":"..."}
  {"type":"transcript",   "event":"partial", "text":"..."}
  {"type":"transcript",   "event":"final",   "text":"..."}
  {"type":"session_end",  "full_text":"..."}
  {"type":"pong"}
  {"type":"error",        "message":"..."}
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect

from app.ai.base import SpeechToTextProvider, TranscriptEvent, TranscriptEventType
from app.ai.whisper_provider import WhisperProvider
from app.core.security import decode_access_token
from app.database import get_database
from app.repositories.transcription_repository import MongoTranscriptionRepository
from app.repositories.user_repository import MongoUserRepository
from app.services.transcription_service import TranscriptionService
from app.utils.audio import chunk_pcm, compute_rms_level, normalize_to_linear16
from app.websocket.manager import ConnectionManager

logger = logging.getLogger(__name__)

# Maximum raw audio bytes accepted per WebSocket message (5 MB safety cap)
_MAX_AUDIO_BYTES = 5 * 1024 * 1024


def _build_provider(language: str = "en") -> SpeechToTextProvider:
    """
    Factory — creates WhisperProvider for FREE local speech-to-text.
    
    Whisper runs locally on your machine - no API keys, no billing!
    Model downloads automatically on first run (~150MB for base model).
    
    Supported model sizes:
      - tiny:   fastest, lowest accuracy (~1GB RAM)
      - base:   good balance (DEFAULT)
      - small:  better accuracy (~2GB RAM)
      - medium: high accuracy (~5GB RAM)
      - large:  best accuracy (~10GB RAM)
    """
    from app.core.config import get_settings
    settings = get_settings()
    
    # Get model size from config (default: base)
    model_size = getattr(settings, 'whisper_model_size', 'base')
    
    return WhisperProvider(model_size=model_size, language=language)


async def _authenticate(token: Optional[str]) -> Optional[str]:
    """
    Validate the JWT token from the query string.
    Returns user_id on success, None on failure.
    """
    if not token:
        return None
    user_id = decode_access_token(token)
    if not user_id:
        return None
    # Verify user still exists in DB
    try:
        db = get_database()
        repo = MongoUserRepository(db)
        user = await repo.get_by_id(user_id)
        return user.id if user else None
    except Exception as exc:
        logger.error("WS auth DB lookup failed: %s", exc)
        return None


async def handle_transcription_websocket(
    websocket: WebSocket,
    token: Optional[str],
    conn_manager: ConnectionManager,
    language: str = "en",
) -> None:
    """
    Main WebSocket handler coroutine.
    Called once per connection from the FastAPI route.
    """
    # ── 1. Authenticate ───────────────────────────────────────────────────────
    user_id = await _authenticate(token)
    if user_id is None:
        await websocket.close(code=4001, reason="Unauthorized")
        return

    # ── 2. Register connection ────────────────────────────────────────────────
    session = await conn_manager.connect(websocket, user_id)
    session_id = session.session_id
    _session_start = time.monotonic()

    await conn_manager.send_json(session_id, {
        "type": "connected",
        "session_id": session_id,
    })

    # Accumulate final transcript segments during this session
    final_texts: list[str] = []
    provider: Optional[SpeechToTextProvider] = None
    receive_task: Optional[asyncio.Task] = None

    try:
        # ── 3. Initialise AI provider ─────────────────────────────────────────
        provider = _build_provider(language=language)
        try:
            await provider.connect()
        except Exception as exc:
            logger.error("WS provider connect failed session=%s: %s", session_id, exc)
            await conn_manager.send_json(session_id, {
                "type": "error",
                "message": "AI provider unavailable. Check your API key configuration.",
            })
            await conn_manager.disconnect(session_id)
            return

        await conn_manager.send_json(session_id, {"type": "provider_ready"})
        session.is_recording = True

        # ── 4. Start receive task (runs concurrently with audio ingestion) ────
        async def _relay_transcripts():
            """Relay Gemini transcript events to the client WebSocket."""
            try:
                async for event in provider.receive_transcription():
                    if event.type == TranscriptEventType.PARTIAL:
                        await conn_manager.send_json(session_id, {
                            "type": "transcript",
                            "event": "partial",
                            "text": event.text,
                        })
                    elif event.type == TranscriptEventType.FINAL:
                        final_texts.append(event.text)
                        await conn_manager.send_json(session_id, {
                            "type": "transcript",
                            "event": "final",
                            "text": event.text,
                        })
                    elif event.type == TranscriptEventType.ERROR:
                        await conn_manager.send_json(session_id, {
                            "type": "error",
                            "message": event.error_message or "Transcription error",
                        })
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.error("WS relay error session=%s: %s", session_id, exc)

        receive_task = asyncio.create_task(_relay_transcripts())

        # ── 5. Main audio ingestion loop ──────────────────────────────────────
        while True:
            try:
                raw = await websocket.receive()
            except WebSocketDisconnect:
                logger.info("WS client disconnected session=%s", session_id)
                break

            # Binary frame → audio chunk
            if "bytes" in raw and raw["bytes"] is not None:
                audio_bytes: bytes = raw["bytes"]

                if len(audio_bytes) > _MAX_AUDIO_BYTES:
                    logger.warning(
                        "WS oversized audio frame %d bytes session=%s",
                        len(audio_bytes), session_id,
                    )
                    continue

                # Normalize to 16-bit LE PCM @ 16 kHz (no-op if already correct)
                pcm = normalize_to_linear16(audio_bytes)

                # Send RMS level back for waveform visualisation
                rms = compute_rms_level(pcm)
                await conn_manager.send_json(session_id, {
                    "type": "audio_level",
                    "level": round(rms, 3),
                })

                # Forward to AI provider in 100 ms chunks
                for chunk in chunk_pcm(pcm):
                    try:
                        await provider.send_audio(chunk)
                    except Exception as exc:
                        logger.error(
                            "WS send_audio error session=%s: %s", session_id, exc
                        )
                        await conn_manager.send_json(session_id, {
                            "type": "error",
                            "message": "Audio forwarding failed.",
                        })

                continue

            # Text / JSON frame
            if "text" in raw and raw["text"] is not None:
                try:
                    msg = json.loads(raw["text"])
                except json.JSONDecodeError:
                    continue

                msg_type = msg.get("type")

                if msg_type == "stop":
                    logger.info("WS stop requested session=%s", session_id)
                    break

                if msg_type == "ping":
                    await conn_manager.send_json(session_id, {"type": "pong"})
                    continue

                if msg_type == "error":
                    code = msg.get("code", "unknown")
                    logger.warning(
                        "WS client error session=%s code=%s", session_id, code
                    )
                    if code == "mic_denied":
                        await conn_manager.send_json(session_id, {
                            "type": "error",
                            "message": "Microphone access was denied. "
                                       "Please allow microphone permissions and try again.",
                        })
                    break

    except WebSocketDisconnect:
        logger.info("WS disconnected (outer) session=%s", session_id)

    except Exception as exc:
        logger.exception("WS unexpected error session=%s: %s", session_id, exc)
        try:
            await conn_manager.send_json(session_id, {
                "type": "error",
                "message": "An unexpected server error occurred.",
            })
        except Exception:
            pass

    finally:
        # ── 6. Cleanup ────────────────────────────────────────────────────────
        session.is_recording = False

        # Cancel the receive task
        if receive_task and not receive_task.done():
            receive_task.cancel()
            try:
                await asyncio.wait_for(receive_task, timeout=3.0)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass

        # Close the AI provider
        if provider:
            try:
                await provider.close()
            except Exception as exc:
                logger.warning("WS provider close error session=%s: %s", session_id, exc)

        # Send session summary
        full_text = " ".join(final_texts).strip()
        duration = max(0.0, time.monotonic() - _session_start)

        # Persist the completed session as a transcription (best-effort —
        # a DB hiccup must not break the client's session_end handshake).
        saved_id: Optional[str] = None
        if full_text:
            try:
                db = get_database()
                svc = TranscriptionService(MongoTranscriptionRepository(db))
                saved = await svc.create(
                    user_id=user_id,
                    content=full_text,
                    language=language,
                    duration_seconds=round(duration, 2),
                )
                saved_id = saved.id
            except Exception as exc:
                logger.error(
                    "WS persist transcription failed session=%s: %s",
                    session_id, exc,
                )

        try:
            await conn_manager.send_json(session_id, {
                "type": "session_end",
                "full_text": full_text,
                "duration_seconds": round(duration, 2),
                "language": language,
                "transcription_id": saved_id,
            })
        except Exception:
            pass

        await conn_manager.disconnect(session_id)
        logger.info(
            "WS session complete session=%s chars=%d",
            session_id, len(full_text),
        )
