"""
FastAPI WebSocket router for the live transcription endpoint.

WS /ws/transcribe?token=<JWT>

The JWT is passed as a query parameter because the browser WebSocket
API does not support custom headers.  The token is validated server-side
before any audio is accepted.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Query, WebSocket

from app.websocket.handler import handle_transcription_websocket
from app.websocket.manager import manager

router = APIRouter(tags=["WebSocket"])


@router.websocket("/ws/transcribe")
async def transcribe_ws(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None, description="JWT access token"),
    language: str = Query(
        default="en",
        pattern="^(en|hi|hinglish)$",
        description="Transcription language hint: en, hi, or hinglish",
    ),
) -> None:
    """
    Real-time speech-to-text WebSocket endpoint.

    **Authentication**: pass the JWT access token as `?token=<value>`.

    **Audio format**: send binary frames containing raw 16-bit signed
    little-endian PCM audio at 16 000 Hz, mono channel.  The browser
    AudioWorklet converts Float32 microphone data to Int16 PCM before
    sending.

    **Events received** (JSON text frames):
    - `{"type": "stop"}`  — stop recording and close the session
    - `{"type": "ping"}`  — keepalive ping
    - `{"type": "error", "code": "mic_denied"}` — microphone permission error

    **Events sent** (JSON text frames):
    - `{"type": "connected",   "session_id": "..."}`
    - `{"type": "provider_ready"}`
    - `{"type": "transcript",  "event": "partial", "text": "..."}`
    - `{"type": "transcript",  "event": "final",   "text": "..."}`
    - `{"type": "audio_level", "level": 0.0–1.0}`
    - `{"type": "session_end", "full_text": "..."}`
    - `{"type": "pong"}`
    - `{"type": "error",       "message": "..."}`
    """
    await handle_transcription_websocket(
        websocket=websocket,
        token=token,
        conn_manager=manager,
        language=language.lower(),
    )
