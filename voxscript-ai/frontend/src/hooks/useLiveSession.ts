"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  useAudioCapture,
  type AudioCaptureError,
} from "@/hooks/useAudioCapture";
import {
  useTranscriptionSocket,
  type ServerMessage,
  type SocketStatus,
} from "@/hooks/useTranscriptionSocket";

export type LiveSessionStatus =
  | "idle"         // before first start
  | "starting"     // mic request + ws connect in flight
  | "recording"    // audio flowing, transcripts arriving
  | "stopping"     // stop sent, waiting for session_end
  | "ended"        // session_end received (success)
  | "error";       // fatal error (mic denied, unauthorized, ws failed)

export interface LiveSessionState {
  status: LiveSessionStatus;
  partial: string;
  finals: string[];
  level: number;              // 0..1, from audio_level events
  elapsedSeconds: number;
  error: string | null;
  errorCode: AudioCaptureError["code"] | "unauthorized" | "server" | null;
  sessionResult: {
    fullText: string;
    durationSeconds: number;
    language: string;
    transcriptionId: string | null;
  } | null;
}

const STOP_TIMEOUT_MS = 8000;

export function useLiveSession() {
  const [state, setState] = useState<LiveSessionState>({
    status: "idle",
    partial: "",
    finals: [],
    level: 0,
    elapsedSeconds: 0,
    error: null,
    errorCode: null,
    sessionResult: null,
  });

  const socketRef = useRef<{ sendAudio: (b: ArrayBuffer) => void } | null>(null);
  const startedAtRef = useRef<number | null>(null);
  const stopTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const patch = useCallback((p: Partial<LiveSessionState>) => {
    setState((s) => ({ ...s, ...p }));
  }, []);

  const handleMessage = useCallback(
    (msg: ServerMessage) => {
      switch (msg.type) {
        case "connected":
        case "provider_ready":
        case "pong":
          break;
        case "transcript":
          if (msg.event === "partial") {
            patch({ partial: msg.text });
          } else {
            setState((s) => ({
              ...s,
              partial: "",
              finals: [...s.finals, msg.text],
            }));
          }
          break;
        case "audio_level":
          patch({ level: msg.level });
          break;
        case "session_end":
          if (stopTimerRef.current) clearTimeout(stopTimerRef.current);
          patch({
            status: "ended",
            sessionResult: {
              fullText: msg.full_text,
              durationSeconds: msg.duration_seconds,
              language: msg.language,
              transcriptionId: msg.transcription_id,
            },
          });
          break;
        case "error":
          patch({
            status: "error",
            error: msg.message,
            errorCode: "server",
          });
          break;
      }
    },
    [patch],
  );

  const socket = useTranscriptionSocket({
    onMessage: handleMessage,
    onStatusChange: (s: SocketStatus) => {
      if (s === "ready" && startedAtRef.current) {
        patch({ status: "recording" });
      }
    },
    onClose: (reason) => {
      if (reason === "unauthorized") {
        patch({
          status: "error",
          error: "Your session expired. Please sign in again.",
          errorCode: "unauthorized",
        });
      } else if (reason === "server_closed" && state.status === "recording") {
        patch({
          status: "error",
          error: "The connection was closed unexpectedly.",
          errorCode: "server",
        });
      }
    },
  });
  socketRef.current = socket;

  // Audio capture — chunks are forwarded to the WebSocket.
  const capture = useAudioCapture({
    onChunk: (buffer) => socketRef.current?.sendAudio(buffer),
  });

  // Elapsed-time ticker.
  useEffect(() => {
    if (state.status !== "recording") return;
    const id = setInterval(() => {
      if (startedAtRef.current) {
        const secs = Math.floor(
          (Date.now() - startedAtRef.current) / 1000,
        );
        patch({ elapsedSeconds: secs });
      }
    }, 1000);
    return () => clearInterval(id);
  }, [state.status, patch]);

  const start = useCallback(
    async (language: string = "en") => {
      setState({
        status: "starting",
        partial: "",
        finals: [],
        level: 0,
        elapsedSeconds: 0,
        error: null,
        errorCode: null,
        sessionResult: null,
      });

      // Request microphone first so a permission denial aborts early.
      const micError = await capture.start();
      if (micError) {
        patch({
          status: "error",
          error: micError.message,
          errorCode: micError.code,
        });
        return;
      }

      startedAtRef.current = Date.now();
      socket.connect(language);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [capture, socket, patch],
  );

  const stop = useCallback(() => {
    if (state.status !== "recording") return;
    patch({ status: "stopping", partial: "" });
    capture.stop();
    socket.sendStop();

    // Guard: if the server never answers with session_end, wrap up locally.
    stopTimerRef.current = setTimeout(() => {
      patch({
        status: "ended",
        sessionResult: null,
        error: "Session ended, but the server did not confirm the save. Your transcript may not have been stored.",
        errorCode: "server",
      });
      socket.close();
    }, STOP_TIMEOUT_MS);
  }, [state.status, capture.stop, socket, patch]);

  const reset = useCallback(() => {
    if (stopTimerRef.current) clearTimeout(stopTimerRef.current);
    capture.stop();
    socket.close();
    startedAtRef.current = null;
    setState({
      status: "idle",
      partial: "",
      finals: [],
      level: 0,
      elapsedSeconds: 0,
      error: null,
      errorCode: null,
      sessionResult: null,
    });
  }, [capture, socket]);

  return {
    ...state,
    start,
    stop,
    reset,
  };
}
