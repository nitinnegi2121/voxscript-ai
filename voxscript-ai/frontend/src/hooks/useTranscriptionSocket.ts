"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { getStoredToken } from "@/lib/api-client";

// ── Message types ─────────────────────────────────────────────────────────────

export type ServerMessage =
  | { type: "connected"; session_id: string }
  | { type: "provider_ready" }
  | { type: "transcript"; event: "partial" | "final"; text: string }
  | { type: "audio_level"; level: number }
  | {
      type: "session_end";
      full_text: string;
      duration_seconds: number;
      language: string;
      transcription_id: string | null;
    }
  | { type: "pong" }
  | { type: "error"; message: string };

export type SocketStatus =
  | "disconnected"
  | "connecting"
  | "connected"   // TCP open, waiting for provider_ready
  | "ready"       // provider_ready received — audio may flow
  | "closed";

export type SocketCloseReason =
  | "unauthorized"   // close code 4001
  | "network_error"  // onerror fired before close
  | "server_closed"  // any other server-initiated close
  | "manual";        // client called close() deliberately

export interface SocketHandlers {
  onMessage: (msg: ServerMessage) => void;
  onStatusChange?: (status: SocketStatus) => void;
  onClose?: (reason: SocketCloseReason) => void;
}

const WS_BASE = process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000";

// Send a ping every 25 s — stays under most load-balancer idle timeouts
// (Nginx default 60 s, AWS ALB 60 s, Cloudflare 100 s).
const PING_INTERVAL_MS = 25_000;

// ── Hook ──────────────────────────────────────────────────────────────────────

export function useTranscriptionSocket(handlers: SocketHandlers) {
  const wsRef           = useRef<WebSocket | null>(null);
  const pingIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  // Track whether onerror fired so onclose can report the right reason.
  const hadNetworkErrorRef = useRef(false);
  // Gate: only allow sendAudio once provider_ready has been received.
  const providerReadyRef   = useRef(false);

  const [status, setStatus]           = useState<SocketStatus>("disconnected");
  const [closeReason, setCloseReason] = useState<SocketCloseReason | null>(null);

  // Keep handler callbacks in a ref so connect/sendAudio/close never need
  // to be re-created when the parent re-renders.
  const handlersRef = useRef(handlers);
  useEffect(() => {
    handlersRef.current = handlers;
  }, [handlers]);

  const setStat = useCallback((s: SocketStatus) => {
    setStatus(s);
    handlersRef.current.onStatusChange?.(s);
  }, []);

  const teardown = useCallback(() => {
    if (pingIntervalRef.current) {
      clearInterval(pingIntervalRef.current);
      pingIntervalRef.current = null;
    }
    providerReadyRef.current   = false;
    hadNetworkErrorRef.current = false;
    wsRef.current              = null;
    setStat("closed");
  }, [setStat]);

  const connect = useCallback(
    (language = "en") => {
      // Prevent double-connects (e.g. React Strict Mode double-invoke)
      if (wsRef.current) return;

      const token = getStoredToken();
      if (!token) {
        handlersRef.current.onMessage({
          type: "error",
          message: "Not authenticated. Please sign in again.",
        });
        return;
      }

      hadNetworkErrorRef.current = false;
      providerReadyRef.current   = false;
      setCloseReason(null);
      setStat("connecting");

      const url = `${WS_BASE}/ws/transcribe?token=${encodeURIComponent(token)}&language=${encodeURIComponent(language)}`;
      const ws  = new WebSocket(url);
      ws.binaryType = "arraybuffer";
      wsRef.current = ws;

      ws.onopen = () => {
        setStat("connected");

        // Start the keepalive ping now that the connection is open.
        // The server echoes {"type":"pong"} — we don't need to act on it,
        // but it also proves the round-trip is alive.
        pingIntervalRef.current = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "ping" }));
          }
        }, PING_INTERVAL_MS);
      };

      ws.onmessage = (ev: MessageEvent) => {
        // We only expect text frames from the server.
        if (typeof ev.data !== "string") return;
        let msg: ServerMessage;
        try {
          msg = JSON.parse(ev.data) as ServerMessage;
        } catch {
          return; // malformed JSON — server logs it
        }
        if (msg.type === "provider_ready") {
          providerReadyRef.current = true;
          setStat("ready");
        }
        handlersRef.current.onMessage(msg);
      };

      ws.onerror = () => {
        // onerror always fires before onclose on network failures.
        // We just set a flag here; onclose does the teardown so that
        // cleanup only happens once regardless of the error path.
        hadNetworkErrorRef.current = true;
      };

      ws.onclose = (ev: CloseEvent) => {
        let reason: SocketCloseReason;
        if (ev.code === 4001) {
          reason = "unauthorized";
        } else if (hadNetworkErrorRef.current) {
          reason = "network_error";
        } else {
          reason = "server_closed";
        }
        setCloseReason(reason);
        teardown();
        handlersRef.current.onClose?.(reason);
      };
    },
    [setStat, teardown],
  );

  // sendAudio is ONLY forwarded once provider_ready has been received.
  // Sending audio before that causes the backend to silently drop frames
  // (they arrive before the Gemini session is open).
  const sendAudio = useCallback((buffer: ArrayBuffer) => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN && providerReadyRef.current) {
      ws.send(buffer);
    }
  }, []);

  const sendStop = useCallback(() => {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "stop" }));
    }
  }, []);

  const close = useCallback(() => {
    const ws = wsRef.current;
    if (!ws) return;
    if (
      ws.readyState === WebSocket.OPEN ||
      ws.readyState === WebSocket.CONNECTING
    ) {
      ws.close(1000, "Client stopped");
    }
    setCloseReason("manual");
    teardown();
  }, [teardown]);

  // Cleanup on unmount.
  useEffect(
    () => () => {
      const ws = wsRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.close(1000, "Unmount");
      }
      if (pingIntervalRef.current) clearInterval(pingIntervalRef.current);
    },
    [],
  );

  return { status, closeReason, connect, sendAudio, sendStop, close };
}
