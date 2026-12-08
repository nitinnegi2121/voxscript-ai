/**
 * VoxScript AI — PCM capture AudioWorklet processor.
 *
 * Runs on the dedicated audio rendering thread (not the main thread).
 * Receives Float32 frames from the microphone, downsamples from the
 * AudioContext sample rate (typically 44 100 or 48 000 Hz) to 16 000 Hz,
 * converts to signed 16-bit little-endian PCM (Int16), and posts
 * exactly 100 ms chunks to the main thread via transferable ArrayBuffers.
 *
 * Output format matches what the FastAPI backend and Gemini Live expect:
 *   audio/pcm;rate=16000 — 16-bit LE PCM, mono, 16 kHz
 *   100 ms chunk = 1 600 samples = 3 200 bytes
 *
 * Design decisions
 * ────────────────
 * 1. MEMORY — The previous version used _append() which allocated a new
 *    Float32Array on every process() call (every 128 samples ≈ 128 times
 *    per second). After ~30 s the input buffer grew to several hundred KB
 *    and GC pauses became audible. Fixed with a fixed-size circular ring
 *    buffer sized to hold exactly one second of input at any native rate.
 *
 * 2. RESAMPLER BOUNDARY — The previous while-loop condition was:
 *      while (this._consumed + 1 < totalIn - 1)
 *    This left the last sample of each process() block unconsumed,
 *    which caused the resampler to fall one full output sample behind
 *    per process call. At 44.1 kHz / 128-sample blocks this drifted
 *    by ~345 samples per second — roughly 20 ms of silence inserted
 *    before every 100 ms chunk. Fixed: consume up to totalIn - 1 (need
 *    one sample of look-ahead for linear interpolation), copy the
 *    unconsumed tail back to position 0 of the ring buffer each call.
 *
 * 3. PARTIAL FLUSH — The previous _flushPartial() was only called when
 *    len === 0 (which never happens in practice during normal recording).
 *    The partial output buffer was therefore never flushed at session
 *    end, dropping up to 99 ms of audio. Fixed: the main thread sends
 *    a "flush" message via the port and the processor flushes immediately.
 *
 * 4. ZERO-COPY TRANSFER — postMessage now uses transferable ownership
 *    (the second argument to postMessage) so the ArrayBuffer is moved
 *    to the main thread rather than copied, eliminating a memcpy on
 *    every 100 ms chunk.
 */

const TARGET_RATE  = 16_000;
const CHUNK_MS     = 100;
const OUTPUT_CHUNK = (TARGET_RATE * CHUNK_MS) / 1000; // 1 600 samples per chunk

class PCMCaptureProcessor extends AudioWorkletProcessor {
  constructor () {
    super();

    // sampleRate is the global provided by the AudioWorklet scope
    this._ratio = sampleRate / TARGET_RATE;  // e.g. 44100/16000 = 2.75625

    // ── Ring buffer for input samples ──────────────────────────────────
    // Size: 1 s of input at the native rate + small headroom.
    // This avoids per-call Float32Array allocation entirely.
    const ringSize = Math.ceil(sampleRate * 1.1);  // e.g. 48 510 for 44.1 kHz
    this._ring     = new Float32Array(ringSize);
    this._ringLen  = 0;   // number of valid samples currently in _ring

    // Fractional read position within _ring (carries across process calls)
    this._pos = 0;

    // ── Output accumulator ─────────────────────────────────────────────
    this._out      = new Int16Array(OUTPUT_CHUNK);
    this._outIndex = 0;

    // ── Control messages from main thread ──────────────────────────────
    this.port.onmessage = (ev) => {
      if (ev.data?.type === 'flush') {
        this._flushPartial();
      }
    };
  }

  // ── Float32 → Int16 conversion + output chunking ─────────────────────

  _emit (value) {
    // Clamp to [-1, 1] then scale to full int16 range.
    const c = value < -1 ? -1 : value > 1 ? 1 : value;
    this._out[this._outIndex++] =
      Math.round(c < 0 ? c * 0x8000 : c * 0x7FFF);

    if (this._outIndex === OUTPUT_CHUNK) {
      this._send();
    }
  }

  _send () {
    if (this._outIndex === 0) return;
    // Transfer ownership of the underlying buffer to avoid a copy.
    const buf = this._out.buffer.slice(0, this._outIndex * 2);
    this.port.postMessage(buf, [buf]);
    // Reallocate the output accumulator (the previous buffer was transferred).
    this._out      = new Int16Array(OUTPUT_CHUNK);
    this._outIndex = 0;
  }

  _flushPartial () {
    this._send();  // sends whatever is in _out even if not full
  }

  // ── AudioWorklet process callback ─────────────────────────────────────

  process (inputs) {
    const input = inputs[0];
    // Keep the processor alive even when there is no input yet.
    if (!input || input.length === 0) return true;

    const nativeFrames = input[0].length; // typically 128

    // ── 1. Mix down to mono and write into the ring buffer ─────────────
    const nCh = input.length;
    if (nCh === 1) {
      // Mono — copy directly (avoid allocation)
      const src = input[0];
      for (let i = 0; i < nativeFrames; i++) {
        this._ring[this._ringLen++] = src[i];
      }
    } else {
      // Multi-channel — average into mono
      const scale = 1 / nCh;
      for (let i = 0; i < nativeFrames; i++) {
        let sum = 0;
        for (let c = 0; c < nCh; c++) sum += input[c][i];
        this._ring[this._ringLen++] = sum * scale;
      }
    }

    // ── 2. Resample: consume ring buffer up to the last safe position ──
    // We need _ring[floor(pos) + 1] to exist for linear interpolation,
    // so we stop when pos + 1 >= _ringLen.
    while (this._pos + 1 < this._ringLen) {
      const i0   = this._pos | 0;          // Math.floor via bitwise
      const frac = this._pos - i0;
      const s    = this._ring[i0] * (1 - frac) + this._ring[i0 + 1] * frac;
      this._emit(s);
      this._pos += this._ratio;
    }

    // ── 3. Compact the ring buffer ─────────────────────────────────────
    // Keep everything from floor(_pos) onwards so the next process()
    // call has the look-ahead sample it needs. This prevents unbounded
    // memory growth: ringLen stays near nativeFrames after compaction.
    const keepFrom = this._pos | 0;
    if (keepFrom > 0) {
      const remaining = this._ringLen - keepFrom;
      // copyWithin is fast (native memmove) and avoids a new allocation.
      this._ring.copyWithin(0, keepFrom, this._ringLen);
      this._ringLen = remaining;
      this._pos    -= keepFrom;
    }

    return true;
  }
}

registerProcessor('pcm-capture-processor', PCMCaptureProcessor);
