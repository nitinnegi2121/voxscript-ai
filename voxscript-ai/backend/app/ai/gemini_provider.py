"""
GeminiLiveProvider — SpeechToTextProvider backed by the Gemini Live API.

Uses the google-genai SDK (google.genai >= 1.5), the only SDK that
supports the Live streaming protocol.

Audio format contract
─────────────────────
Input  : raw 16-bit signed little-endian PCM, mono, 16 000 Hz.
         The WebSocket handler is responsible for ensuring this format
         before calling send_audio().
Output : TranscriptEvent stream — PARTIAL events while the user speaks,
         FINAL event per committed utterance, ERROR on upstream failure.

Session lifecycle
─────────────────
  1.  connect(language)  → opens client.aio.live.connect() context
  2.  send_audio()       → sends PCM blobs via send_realtime_input(media=...)
  3.  receive_transcription() → async-generator over events from Gemini
  4.  close()            → signals audio_stream_end, drains, closes session

Deduplication
─────────────
Gemini Live sometimes re-emits the same FINAL text across consecutive
responses (observed with longer Hinglish sentences). We track the last
committed text and silently drop exact duplicates.

Hinglish / multilingual support
────────────────────────────────
The system_instruction tells the model to transcribe code-switched
speech verbatim and not translate Hindi to English or vice-versa.
The language hint from the UI is forwarded here so the model knows
which language mix to expect.

Thread / task safety
────────────────────
send_audio() and receive_transcription() run as separate concurrent
asyncio tasks (producer/consumer). The send queue is not needed here
because send_realtime_input is non-blocking at the SDK level, but we
keep _closed/_audio_ended flags to prevent use-after-close.
"""
from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator, Optional

from app.ai.base import SpeechToTextProvider, TranscriptEvent, TranscriptEventType
from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Lazy import — keeps startup fast and avoids import errors when
# GEMINI_API_KEY is not set (e.g. during unit tests with mocked provider).
_genai = None
_types = None


def _import_genai() -> None:
    global _genai, _types
    if _genai is None:
        from google import genai          # type: ignore[import-untyped]
        from google.genai import types    # type: ignore[import-untyped]
        _genai = genai
        _types = types


# Audio MIME type Gemini Live expects for raw PCM
_AUDIO_MIME = "audio/pcm;rate=16000"

# Default Live-capable model. gemini-1.5-flash does NOT support Live —
# the config validator now enforces gemini-2.0-flash-live-001 as default,
# but this constant serves as a final safety net.
_DEFAULT_MODEL = "gemini-2.0-flash-live-001"

# System instructions per language mode.
# These are sent once at session connect time and persist for the session.
_SYSTEM_INSTRUCTIONS: dict[str, str] = {
    "en": (
        "You are a real-time speech transcription engine. "
        "Transcribe every word the user speaks exactly as spoken — "
        "do not correct grammar, do not add punctuation that was not implied, "
        "do not translate or paraphrase. Output only the transcription."
    ),
    "hi": (
        "आप एक रियल-टाइम भाषण transcription engine हैं। "
        "उपयोगकर्ता जो बोले उसे हिंदी में ज्यों का त्यों transcribe करें। "
        "अनुवाद न करें, सुधार न करें, केवल transcription दें।"
    ),
    "hinglish": (
        "You are a real-time speech transcription engine. "
        "The speaker will mix Hindi and English freely (Hinglish / code-switching). "
        "Transcribe every word EXACTLY as spoken: preserve Hindi words in Devanagari "
        "script and English words in Latin script. "
        "Do NOT translate Hindi to English or English to Hindi. "
        "Do NOT correct grammar or spelling. "
        "Do NOT add words that were not spoken. "
        "Output only the verbatim transcription."
    ),
}

# Fall back to English instruction for unknown language codes.
_DEFAULT_SYSTEM_INSTRUCTION = _SYSTEM_INSTRUCTIONS["en"]


class GeminiLiveProvider(SpeechToTextProvider):
    """
    Real-time speech-to-text via Gemini Live API.

    Usage:
        provider = GeminiLiveProvider(language="hinglish")
        async with provider:
            await provider.send_audio(pcm_bytes)
            async for event in provider.receive_transcription():
                handle(event)
    """

    def __init__(
        self,
        model: Optional[str] = None,
        language: str = "en",
    ) -> None:
        settings = get_settings()
        self._api_key: str = settings.gemini_api_key
        # settings.gemini_model is now "gemini-2.0-flash-live-001" by default;
        # _DEFAULT_MODEL is only reached if both model arg and settings are empty.
        self._model: str = model or settings.gemini_model or _DEFAULT_MODEL
        self._language: str = language.lower()

        self._session = None     # set by connect()
        self._client = None
        self._ctx = None         # async context manager handle
        self._audio_ended: bool = False
        self._closed: bool = False

        # Deduplication: track the last committed FINAL text to drop
        # exact re-emissions from the model.
        self._last_final: str = ""

    # ── SpeechToTextProvider interface ───────────────────────────────────────

    async def connect(self) -> None:
        """Open the Gemini Live session with language-aware system instruction."""
        _import_genai()

        if not self._api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not configured. "
                "Set it in your .env file and restart the server."
            )

        logger.info(
            "GeminiLiveProvider: connecting  model=%s  language=%s",
            self._model, self._language,
        )

        self._client = _genai.Client(api_key=self._api_key)

        system_instruction = _SYSTEM_INSTRUCTIONS.get(
            self._language, _DEFAULT_SYSTEM_INSTRUCTION
        )

        config = _types.LiveConnectConfig(
            response_modalities=["TEXT"],
            # input_audio_transcription enables the dedicated transcription
            # path which yields interim_input_transcription (PARTIAL) and
            # input_transcription (FINAL) fields in server_content.
            input_audio_transcription=_types.AudioTranscriptionConfig(),
            system_instruction=system_instruction,
        )

        self._ctx = self._client.aio.live.connect(
            model=self._model,
            config=config,
        )
        self._session = await self._ctx.__aenter__()
        self._closed = False
        self._audio_ended = False
        self._last_final = ""
        logger.info("GeminiLiveProvider: session established")

    async def send_audio(self, audio_bytes: bytes) -> None:
        """
        Send a raw PCM chunk to Gemini.

        The SDK's send_realtime_input accepts a MediaChunk via the
        `media` keyword — this is the correct path for inline audio
        in google-genai >= 1.5. The older `audio=Blob(...)` signature
        still works in some versions but is deprecated.
        """
        if self._session is None:
            raise RuntimeError("GeminiLiveProvider.connect() must be called first.")
        if self._closed or self._audio_ended:
            return
        try:
            await self._session.send_realtime_input(
                media=_types.Blob(data=audio_bytes, mime_type=_AUDIO_MIME),
            )
        except Exception as exc:
            logger.error("GeminiLiveProvider: send_audio error: %s", exc)
            raise

    async def receive_transcription(self) -> AsyncIterator[TranscriptEvent]:
        """
        Async generator — yields TranscriptEvents as Gemini responds.

        PARTIAL  ← server_content.interim_input_transcription.text
        FINAL    ← server_content.input_transcription.text
        ERROR    ← any exception from the receive loop

        Exact-duplicate FINAL segments are suppressed here (the model
        occasionally re-emits the last sentence at turn boundaries).
        """
        if self._session is None:
            raise RuntimeError("GeminiLiveProvider.connect() must be called first.")

        try:
            async for response in self._session.receive():
                # The Live API can return several response shapes;
                # we only care about server_content for transcription.
                server_content = getattr(response, "server_content", None)
                if server_content is None:
                    continue

                # ── PARTIAL (interim) ─────────────────────────────────────
                interim = getattr(server_content, "interim_input_transcription", None)
                if interim is not None:
                    text = getattr(interim, "text", None) or ""
                    if text.strip():
                        yield TranscriptEvent(
                            type=TranscriptEventType.PARTIAL,
                            text=text,
                        )

                # ── FINAL (committed utterance) ───────────────────────────
                final = getattr(server_content, "input_transcription", None)
                if final is not None:
                    text = getattr(final, "text", None) or ""
                    text = text.strip()
                    if text and text != self._last_final:
                        self._last_final = text
                        yield TranscriptEvent(
                            type=TranscriptEventType.FINAL,
                            text=text,
                        )

        except asyncio.CancelledError:
            # Normal path — receive_task is cancelled by the handler's
            # finally block when the session ends cleanly.
            logger.debug("GeminiLiveProvider: receive_transcription cancelled cleanly")
            return
        except Exception as exc:
            logger.error("GeminiLiveProvider: receive error: %s", exc)
            yield TranscriptEvent(
                type=TranscriptEventType.ERROR,
                error_message=str(exc),
            )

    async def close(self) -> None:
        """
        Signal end-of-audio to Gemini and close the session.

        Sending audio_stream_end is essential — without it, Gemini may
        buffer the last partial utterance and never emit the FINAL event
        for it, causing the last sentence to be lost.
        """
        if self._closed:
            return
        self._closed = True

        if self._session is not None and not self._audio_ended:
            try:
                await self._session.send_realtime_input(audio_stream_end=True)
                self._audio_ended = True
                logger.debug("GeminiLiveProvider: audio_stream_end sent")
            except Exception as exc:
                logger.warning(
                    "GeminiLiveProvider: error sending audio_stream_end: %s", exc
                )

        if self._ctx is not None:
            try:
                await self._ctx.__aexit__(None, None, None)
            except Exception as exc:
                logger.warning("GeminiLiveProvider: error closing context: %s", exc)
            finally:
                self._ctx = None
                self._session = None

        logger.info("GeminiLiveProvider: session closed")
