"use client";

import { useCallback, useRef, useState } from "react";

export type AudioCaptureState = "idle" | "requesting" | "recording" | "error";

export interface AudioCaptureError {
  code: "mic_denied" | "not_supported" | "unknown";
  message: string;
}

interface UseAudioCaptureOptions {
  onChunk: (buffer: ArrayBuffer) => void;
}

export interface AudioCaptureControls {
  state: AudioCaptureState;
  error: AudioCaptureError | null;
  start: () => Promise<AudioCaptureError | null>;
  stop: () => void;
}

export function useAudioCapture({
  onChunk,
}: UseAudioCaptureOptions): AudioCaptureControls {
  const [state, setState] = useState<AudioCaptureState>("idle");
  const [error, setError] = useState<AudioCaptureError | null>(null);

  const ctxRef    = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const nodeRef   = useRef<AudioWorkletNode | null>(null);

  // Keep onChunk stable inside the worklet message handler without
  // recreating the AudioWorkletNode when the callback reference changes.
  const onChunkRef = useRef(onChunk);
  onChunkRef.current = onChunk;

  const stop = useCallback(() => {
    // 1. Ask the worklet to flush its partial output buffer before we
    //    disconnect it.  The processor responds synchronously on its
    //    thread, so any remaining <100 ms of audio arrives on the port
    //    before the node is disconnected.
    if (nodeRef.current) {
      nodeRef.current.port.postMessage({ type: "flush" });
      // Give the message one event-loop turn to be delivered, then
      // tear down.  We use a small setTimeout so that any queued
      // onmessage events from the worklet thread drain first.
      const node = nodeRef.current;
      nodeRef.current = null;
      setTimeout(() => {
        node.port.onmessage = null;
        node.disconnect();
      }, 50);
    }

    // 2. Stop every microphone track — releases the OS indicator light.
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }

    // 3. Close the AudioContext — frees the audio thread.
    if (ctxRef.current) {
      ctxRef.current.close().catch(() => null);
      ctxRef.current = null;
    }

    setState("idle");
  }, []);

  const start = useCallback(async (): Promise<AudioCaptureError | null> => {
    setError(null);
    setState("requesting");

    // ── Browser capability check ──────────────────────────────────────
    if (
      typeof window === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof AudioContext === "undefined" ||
      typeof AudioWorkletNode === "undefined"
    ) {
      const err: AudioCaptureError = {
        code: "not_supported",
        message:
          "Your browser does not support the Web Audio API. " +
          "Please use Chrome, Edge, or Firefox.",
      };
      setError(err);
      setState("error");
      return err;
    }

    // ── Microphone permission ─────────────────────────────────────────
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation:    true,
          noiseSuppression:    true,
          autoGainControl:     true,
          // Do not request a specific sampleRate — browsers silently
          // ignore it on many devices and return the default rate anyway.
          // The AudioWorklet resamples to 16 kHz internally.
          channelCount:        1,
        },
      });
    } catch (e) {
      const domErr = e as DOMException;
      const isMicDenied =
        domErr.name === "NotAllowedError" ||
        domErr.name === "PermissionDeniedError";
      const err: AudioCaptureError = {
        code: isMicDenied ? "mic_denied" : "unknown",
        message: isMicDenied
          ? "Microphone access was denied. " +
            "Click the microphone icon in the address bar and select Allow."
          : `Could not access microphone: ${domErr.message}`,
      };
      setError(err);
      setState("error");
      return err;
    }
    streamRef.current = stream;

    // ── AudioContext setup ────────────────────────────────────────────
    // Create the context AFTER getUserMedia so browsers (especially
    // Safari) do not suspend it immediately for lacking user gesture.
    const ctx = new AudioContext();
    ctxRef.current = ctx;

    // Browsers may start the context in "suspended" state if the page
    // was not interacted with recently.  resume() is a no-op when it is
    // already running, so it is always safe to call.
    if (ctx.state === "suspended") {
      try {
        await ctx.resume();
      } catch {
        // Non-fatal — if it stays suspended the worklet will produce
        // silence and we will log the issue below.
      }
    }

    if (ctx.state !== "running") {
      stream.getTracks().forEach((t) => t.stop());
      ctx.close().catch(() => null);
      const err: AudioCaptureError = {
        code: "unknown",
        message:
          "AudioContext could not start. " +
          "Make sure the page is focused and try again.",
      };
      setError(err);
      setState("error");
      return err;
    }

    // ── Load AudioWorklet module ──────────────────────────────────────
    try {
      await ctx.audioWorklet.addModule("/pcm-processor.js");
    } catch (e) {
      stream.getTracks().forEach((t) => t.stop());
      ctx.close().catch(() => null);
      const err: AudioCaptureError = {
        code: "unknown",
        message: `Failed to load audio processor: ${(e as Error).message}`,
      };
      setError(err);
      setState("error");
      return err;
    }

    // ── Wire the graph: MediaStream → WorkletNode ─────────────────────
    // Note: we do NOT connect the worklet output to ctx.destination.
    // On some browsers that creates an audible loopback through speakers.
    // The worklet runs fine as a pure sink — it only uses its input.
    const src    = ctx.createMediaStreamSource(stream);
    const worklet = new AudioWorkletNode(ctx, "pcm-capture-processor", {
      // Request a single output channel so the worklet's process()
      // receives input[0] with exactly one channel array.
      numberOfInputs:  1,
      numberOfOutputs: 0,  // no audio output needed
      channelCount:    1,
      channelCountMode:        "explicit",
      channelInterpretation:   "speakers",
    });
    nodeRef.current = worklet;

    // The worklet posts transferable ArrayBuffers (zero-copy).
    worklet.port.onmessage = (ev: MessageEvent<ArrayBuffer>) => {
      if (ev.data instanceof ArrayBuffer && ev.data.byteLength > 0) {
        onChunkRef.current(ev.data);
      }
    };

    // Connect source → worklet.  No destination connection — see note above.
    src.connect(worklet);

    setState("recording");
    return null;
  }, []); // stable — onChunk accessed via ref

  return { state, error, start, stop };
}
