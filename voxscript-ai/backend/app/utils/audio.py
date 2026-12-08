"""
Audio conversion utilities for the VoxScript AI pipeline.

Browser → Backend conversion
─────────────────────────────
Browsers produce audio in one of these formats depending on the browser
and OS:

  Chrome/Edge  : audio/webm;codecs=opus   (Opus inside a WebM container)
  Firefox      : audio/ogg;codecs=opus    (Opus inside an Ogg container)
  Safari       : audio/mp4;codecs=aac     (AAC inside an MP4 container)

Gemini Live expects:
  audio/pcm;rate=16000  — raw 16-bit signed little-endian PCM, mono, 16 kHz

Conversion strategy
────────────────────
We use the standard-library `struct` module for simple byte-level
manipulation and `audioop` (available in Python ≤ 3.12) for resampling.

For Python 3.13+ where `audioop` is removed, the ffmpeg-python or
`soundfile` + `resampy` stack would replace the audioop calls below.
Since this project targets Python 3.12 we keep audioop to avoid a
system-level ffmpeg dependency on Render.

The frontend can optionally bypass container conversion entirely by
using the `AudioWorkletProcessor` to send raw `Int16Array` PCM chunks
over the WebSocket binary frames.  When the client sends raw PCM the
`is_pcm` flag in the WebSocket message metadata allows the server to
skip conversion and go straight to resampling/chunking.
"""
from __future__ import annotations

import audioop
import logging
import struct
from typing import List, Optional

logger = logging.getLogger(__name__)

# Target format required by Gemini Live
TARGET_SAMPLE_RATE = 16_000
TARGET_SAMPLE_WIDTH = 2        # 16-bit = 2 bytes per sample
TARGET_CHANNELS = 1            # mono

# Chunk size sent to Gemini per call (100 ms of audio @ 16 kHz = 3 200 samples = 6 400 bytes)
CHUNK_BYTES = TARGET_SAMPLE_RATE * TARGET_SAMPLE_WIDTH * 1 // 10


def pcm_resample(
    pcm_bytes: bytes,
    source_rate: int,
    target_rate: int = TARGET_SAMPLE_RATE,
    sample_width: int = TARGET_SAMPLE_WIDTH,
) -> bytes:
    """
    Resample raw PCM audio from source_rate to target_rate.

    Uses audioop.ratecv — no external dependencies.
    Returns resampled bytes at target_rate.
    """
    if source_rate == target_rate:
        return pcm_bytes
    resampled, _state = audioop.ratecv(
        pcm_bytes,
        sample_width,
        TARGET_CHANNELS,
        source_rate,
        target_rate,
        None,
    )
    return resampled


def pcm_stereo_to_mono(pcm_bytes: bytes, sample_width: int = TARGET_SAMPLE_WIDTH) -> bytes:
    """Convert interleaved stereo PCM to mono by averaging channel pairs."""
    return audioop.tomono(pcm_bytes, sample_width, 0.5, 0.5)


def normalize_to_linear16(
    raw_bytes: bytes,
    source_sample_rate: int = TARGET_SAMPLE_RATE,
    source_channels: int = 1,
    source_sample_width: int = TARGET_SAMPLE_WIDTH,
) -> bytes:
    """
    Normalize raw PCM bytes to 16-bit LE mono @ 16 kHz.

    Handles:
      - Stereo → mono conversion
      - 8-bit → 16-bit upsample
      - Sample rate conversion
    """
    data = raw_bytes

    # 1. Convert to 16-bit if needed
    if source_sample_width != 2:
        data = audioop.lin2lin(data, source_sample_width, 2)

    # 2. Stereo → mono
    if source_channels == 2:
        data = pcm_stereo_to_mono(data)

    # 3. Resample to 16 kHz
    if source_sample_rate != TARGET_SAMPLE_RATE:
        data = pcm_resample(data, source_sample_rate, TARGET_SAMPLE_RATE)

    return data


def chunk_pcm(data: bytes, chunk_size: int = CHUNK_BYTES) -> List[bytes]:
    """
    Split a PCM byte buffer into fixed-size chunks suitable for streaming.
    The last chunk may be smaller than chunk_size.
    """
    return [data[i : i + chunk_size] for i in range(0, len(data), chunk_size)]


def compute_rms_level(pcm_bytes: bytes, sample_width: int = TARGET_SAMPLE_WIDTH) -> float:
    """
    Compute RMS audio level (0.0–1.0) for waveform visualisation.

    Uses audioop.rms; returns 0.0 on empty input.
    """
    if not pcm_bytes:
        return 0.0
    rms = audioop.rms(pcm_bytes, sample_width)
    # 32767 is the max value for 16-bit audio
    return min(rms / 32767.0, 1.0)


def webm_opus_to_pcm_note() -> str:
    """
    Document-only function: explains why we ask the frontend to send
    raw PCM instead of a container format.

    Converting WebM/Opus or Ogg/Opus to PCM in-process (without ffmpeg)
    requires either:
      - opuslib (bindings to libopus — not pure Python, needs C compiler)
      - av (PyAV — wraps ffmpeg, large binary)
      - soundfile + resampy (requires libsndfile)

    Decision: the frontend AudioWorklet converts Float32 PCM → Int16 PCM
    and sends it as raw binary WebSocket frames.  This eliminates the
    container decoding step entirely and keeps the backend dependency-free.

    If a future deployment needs to accept container formats from clients
    that cannot run AudioWorklet, the ffmpeg subprocess approach is:

        import subprocess
        result = subprocess.run(
            ["ffmpeg", "-i", "pipe:0", "-f", "s16le",
             "-ar", "16000", "-ac", "1", "pipe:1"],
            input=webm_bytes, capture_output=True,
        )
        return result.stdout
    """
    return __doc__ or ""
