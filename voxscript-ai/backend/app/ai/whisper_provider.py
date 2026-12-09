"""
WhisperProvider — Local Whisper (openai-whisper) for FREE speech-to-text.

This implementation runs Whisper locally on your machine - 100% FREE!
No API keys, no billing, completely offline after model download.

Audio processing:
  - Buffers incoming PCM chunks
  - Transcribes buffered audio periodically (every 3 seconds)
  - Returns FINAL transcripts (no PARTIAL support yet)

Model sizes:
  - tiny: fastest, least accurate (~1GB RAM)
  - base: good balance (~1GB RAM) [DEFAULT]
  - small: better accuracy (~2GB RAM)
  - medium: high accuracy (~5GB RAM)
  - large: best accuracy (~10GB RAM)

First run downloads the model (~150MB for base model).
"""
from __future__ import annotations

import asyncio
import io
import logging
import wave
from typing import AsyncIterator, Optional

from app.ai.base import SpeechToTextProvider, TranscriptEvent, TranscriptEventType

logger = logging.getLogger(__name__)

# Lazy import - only load Whisper when actually used
_WhisperModel = None


def _import_whisper():
    global _WhisperModel
    if _WhisperModel is None:
        try:
            from faster_whisper import WhisperModel
            _WhisperModel = WhisperModel
            logger.info("✓ Faster-Whisper loaded successfully")
        except ImportError:
            logger.error("❌ faster-whisper not installed. Run: pip install faster-whisper")
            raise RuntimeError(
                "faster-whisper package not installed. "
                "Install it with: pip install faster-whisper"
            )


class WhisperProvider(SpeechToTextProvider):
    """
    Local Whisper-based speech-to-text provider (FREE, runs on your PC).

    Usage:
        provider = WhisperProvider(model_size="base", language="en")
        async with provider:
            await provider.send_audio(pcm_bytes)
            async for event in provider.receive_transcription():
                handle(event)
    """

    def __init__(
        self,
        model_size: str = "base",
        language: str = "en",
    ) -> None:
        """
        Initialize Whisper provider.
        
        Args:
            model_size: Whisper model size (tiny, base, small, medium, large)
            language: Language code (en, hi, etc.) - Whisper auto-detects if None
        """
        self._model_size = model_size
        self._language = language if language != "hinglish" else None  # Whisper auto-detects Hinglish
        self._model = None
        self._audio_buffer = bytearray()
        self._is_connected = False
        self._transcription_task = None
        self._stop_event = asyncio.Event()
        self._result_queue: asyncio.Queue = asyncio.Queue()
        
        # Audio format constants (16-bit PCM, mono, 16kHz)
        self._sample_rate = 16000
        self._sample_width = 2  # 16-bit = 2 bytes
        self._channels = 1
        
        # Transcribe every 3 seconds of audio
        self._chunk_duration = 3.0
        self._chunk_size_bytes = int(self._sample_rate * self._sample_width * self._chunk_duration)

    async def connect(self) -> None:
        """Load the Whisper model (downloads on first run)."""
        _import_whisper()
        
        logger.info(f"Loading Faster-Whisper model '{self._model_size}'... (may take 10-30s on first run)")
        
        # Load model in thread pool to avoid blocking
        loop = asyncio.get_event_loop()
        self._model = await loop.run_in_executor(
            None,
            lambda: _WhisperModel(self._model_size, device="cpu", compute_type="int8")
        )
        
        self._is_connected = True
        self._stop_event.clear()
        
        # Start background transcription task
        self._transcription_task = asyncio.create_task(self._transcription_loop())
        
        logger.info(f"✓ Faster-Whisper model '{self._model_size}' loaded and ready!")

    async def send_audio(self, audio_bytes: bytes) -> None:
        """Buffer incoming audio chunks."""
        if not self._is_connected:
            raise RuntimeError("WhisperProvider.connect() must be called first.")
        
        self._audio_buffer.extend(audio_bytes)

    async def receive_transcription(self) -> AsyncIterator[TranscriptEvent]:
        """
        Yield transcription events as they become available.
        
        Note: Whisper processes in chunks, so there's a delay (~3 seconds).
        PARTIAL events are not supported yet - only FINAL transcripts.
        """
        if not self._is_connected:
            raise RuntimeError("WhisperProvider.connect() must be called first.")
        
        try:
            while True:
                # Wait for transcription result with timeout
                try:
                    event = await asyncio.wait_for(self._result_queue.get(), timeout=0.1)
                    yield event
                except asyncio.TimeoutError:
                    # Check if we should stop
                    if self._stop_event.is_set() and self._result_queue.empty():
                        break
                    continue
                    
        except asyncio.CancelledError:
            logger.debug("WhisperProvider: receive_transcription cancelled")
            return

    async def close(self) -> None:
        """Stop transcription and cleanup."""
        if not self._is_connected:
            return
        
        self._stop_event.set()
        
        # Process any remaining audio
        if len(self._audio_buffer) > 0:
            await self._transcribe_buffer()
        
        # Cancel transcription task
        if self._transcription_task:
            self._transcription_task.cancel()
            try:
                await self._transcription_task
            except asyncio.CancelledError:
                pass
        
        self._is_connected = False
        logger.info("WhisperProvider: session closed")

    async def _transcription_loop(self):
        """Background task that periodically transcribes buffered audio."""
        try:
            while not self._stop_event.is_set():
                # Wait for enough audio to accumulate
                await asyncio.sleep(1.0)
                
                # Check if we have enough audio to transcribe
                if len(self._audio_buffer) >= self._chunk_size_bytes:
                    await self._transcribe_buffer()
                    
        except asyncio.CancelledError:
            logger.debug("Transcription loop cancelled")
        except Exception as e:
            logger.error(f"Transcription loop error: {e}")
            await self._result_queue.put(
                TranscriptEvent(
                    type=TranscriptEventType.ERROR,
                    error_message=str(e)
                )
            )

    async def _transcribe_buffer(self):
        """Transcribe the current audio buffer."""
        if len(self._audio_buffer) == 0:
            return
        
        try:
            # Convert PCM buffer to WAV format for Whisper
            audio_data = bytes(self._audio_buffer)
            self._audio_buffer.clear()
            
            # Create WAV file in memory
            wav_buffer = io.BytesIO()
            with wave.open(wav_buffer, 'wb') as wav_file:
                wav_file.setnchannels(self._channels)
                wav_file.setsampwidth(self._sample_width)
                wav_file.setframerate(self._sample_rate)
                wav_file.writeframes(audio_data)
            
            wav_buffer.seek(0)
            
            # Run Whisper transcription in thread pool (CPU-intensive)
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                self._transcribe_audio_sync,
                wav_buffer
            )
            
            # Send result if we got text
            if result and result.strip():
                await self._result_queue.put(
                    TranscriptEvent(
                        type=TranscriptEventType.FINAL,
                        text=result.strip()
                    )
                )
                logger.debug(f"Transcribed: {result[:50]}...")
                
        except Exception as e:
            logger.error(f"Transcription error: {e}")
            await self._result_queue.put(
                TranscriptEvent(
                    type=TranscriptEventType.ERROR,
                    error_message=f"Transcription failed: {str(e)}"
                )
            )

    def _transcribe_audio_sync(self, wav_buffer: io.BytesIO) -> str:
        """
        Synchronous transcription (runs in thread pool).
        
        Args:
            wav_buffer: WAV audio data
            
        Returns:
            Transcribed text
        """
        try:
            # Save to temp file (Whisper expects file path)
            import tempfile
            with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp:
                tmp.write(wav_buffer.read())
                tmp_path = tmp.name
            
            try:
                # Transcribe with Faster-Whisper
                segments, info = self._model.transcribe(
                    tmp_path,
                    language=self._language,
                    beam_size=1,  # Faster processing
                    vad_filter=True  # Filter silence
                )
                
                # Collect all segments
                text_parts = []
                for segment in segments:
                    text_parts.append(segment.text)
                
                return " ".join(text_parts).strip()
            finally:
                # Clean up temp file
                import os
                try:
                    os.unlink(tmp_path)
                except:
                    pass
                    
        except Exception as e:
            logger.error(f"Whisper transcription error: {e}")
            return ""
