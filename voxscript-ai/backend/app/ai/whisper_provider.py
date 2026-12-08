"""
WhisperProvider — adapter stub for a self-hosted Whisper backend.

This class satisfies the SpeechToTextProvider interface and documents
exactly what a Whisper integration would need to implement.
It is NOT functional — it raises NotImplementedError on connect().

Purpose:
  - Demonstrates the adapter pattern required by the architecture.
  - Makes the provider swap visible and testable without a Whisper server.
  - Future implementor only needs to fill in the four abstract methods.

To wire a real Whisper backend:
  1. Run whisper.cpp or faster-whisper as an HTTP/WebSocket server.
  2. Set WHISPER_URL in .env.
  3. Replace the NotImplementedError bodies below with actual HTTP/WS calls.
  4. Swap GeminiLiveProvider for WhisperProvider in the WebSocket handler
     factory (app/websocket/handler.py :: _build_provider()).
"""
from __future__ import annotations

import logging
from typing import AsyncIterator

from app.ai.base import SpeechToTextProvider, TranscriptEvent, TranscriptEventType

logger = logging.getLogger(__name__)


class WhisperProvider(SpeechToTextProvider):
    """
    Adapter interface stub for a Whisper-based STT backend.

    Audio format expected by Whisper (OpenAI API compatible):
      - 16-bit signed PCM, mono, 16 000 Hz (same as Gemini Live)
      - Or a container format (WAV, MP3, …) accepted by the server.
    """

    def __init__(self, endpoint_url: str = "") -> None:
        self._url = endpoint_url
        self._connected = False

    async def connect(self) -> None:
        raise NotImplementedError(
            "WhisperProvider is a stub. "
            "Implement a real Whisper server connection here."
        )

    async def send_audio(self, audio_bytes: bytes) -> None:
        raise NotImplementedError(
            "WhisperProvider is a stub. "
            "Buffer and stream audio_bytes to the Whisper endpoint."
        )

    async def receive_transcription(self) -> AsyncIterator[TranscriptEvent]:
        raise NotImplementedError(
            "WhisperProvider is a stub. "
            "Yield TranscriptEvent(PARTIAL/FINAL) from the Whisper response stream."
        )
        # Satisfy the type checker — this line is unreachable.
        yield TranscriptEvent(type=TranscriptEventType.FINAL, text="")  # pragma: no cover

    async def close(self) -> None:
        raise NotImplementedError(
            "WhisperProvider is a stub. "
            "Close the WebSocket/HTTP connection to the Whisper server."
        )
