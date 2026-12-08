"""
SpeechToTextProvider — abstract interface for all transcription providers.

Any provider (Gemini Live, Whisper, Deepgram, …) must implement this
interface.  The WebSocket handler depends only on this ABC — it never
imports a concrete provider directly.

Transcript event model
──────────────────────
Providers emit TranscriptEvent dataclasses over an async queue.
Two event types:

  PARTIAL  – interim result while the user is still speaking.
             The same words may be revised in the next partial event.
             Never persisted to the database.

  FINAL    – stable, committed transcript for a completed utterance.
             Persisted once the WebSocket session ends.
"""
from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import AsyncIterator, Optional


class TranscriptEventType(str, Enum):
    PARTIAL = "partial"
    FINAL = "final"
    ERROR = "error"
    SESSION_END = "session_end"


@dataclass
class TranscriptEvent:
    type: TranscriptEventType
    text: str = ""
    language: Optional[str] = None      # detected language code
    confidence: Optional[float] = None  # 0.0–1.0 when available
    error_message: Optional[str] = None


class SpeechToTextProvider(ABC):
    """
    Async context-manager interface for a streaming speech-to-text
    provider.

    Typical usage inside the WebSocket handler:

        async with provider:
            await provider.send_audio(chunk)
            async for event in provider.receive_transcription():
                ...
    """

    @abstractmethod
    async def connect(self) -> None:
        """
        Open a session with the upstream AI service.
        Called automatically when entering the context manager.
        """
        ...

    @abstractmethod
    async def send_audio(self, audio_bytes: bytes) -> None:
        """
        Forward a raw audio chunk to the provider.
        audio_bytes must already be in the format the provider expects
        (e.g. 16-bit LE PCM @ 16 kHz for Gemini Live).
        """
        ...

    @abstractmethod
    async def receive_transcription(self) -> AsyncIterator[TranscriptEvent]:
        """
        Async generator that yields TranscriptEvent objects as the
        provider produces them.  Must be safe to iterate concurrently
        with send_audio() calls.
        """
        ...

    @abstractmethod
    async def close(self) -> None:
        """
        Flush any buffered audio, signal end-of-stream to the provider
        and close the upstream connection cleanly.
        Called automatically when exiting the context manager.
        """
        ...

    # ── Context manager helpers ───────────────────────────────────────────────

    async def __aenter__(self) -> "SpeechToTextProvider":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()
