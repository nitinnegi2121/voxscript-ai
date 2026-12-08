"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";

import { RecordingTimer } from "@/components/studio/RecordingTimer";
import { TranscriptPanel } from "@/components/studio/TranscriptPanel";
import { Waveform } from "@/components/studio/Waveform";
import { useLiveSession } from "@/hooks/useLiveSession";
import type { TranscriptionLanguage } from "@/types/api";

const LANGUAGES: { value: TranscriptionLanguage; label: string; hint: string }[] = [
  { value: "en", label: "English", hint: "Best for clean English speech" },
  { value: "hi", label: "हिन्दी", hint: "Best for pure Hindi speech" },
  { value: "hinglish", label: "Hinglish", hint: "Mixed English + Hindi" },
];

export default function NewSessionPage() {
  const session = useLiveSession();
  const queryClient = useQueryClient();
  const [language, setLanguage] = useState<TranscriptionLanguage>("hinglish");
  const [copied, setCopied] = useState(false);

  const {
    status,
    partial,
    finals,
    level,
    elapsedSeconds,
    error,
    errorCode,
    sessionResult,
    start,
    stop,
    reset,
  } = session;

  const recording = status === "recording";
  const busy = status === "starting" || status === "stopping";

  // Refresh dashboard stats and history once a session has been saved.
  useEffect(() => {
    if (status === "ended" && sessionResult?.transcriptionId) {
      void queryClient.invalidateQueries({ queryKey: ["stats"] });
      void queryClient.invalidateQueries({ queryKey: ["transcriptions"] });
    }
  }, [status, sessionResult, queryClient]);

  const fullText =
    sessionResult?.fullText ??
    [...finals, partial].filter(Boolean).join(" ").trim();

  const handleCopy = async () => {
    await navigator.clipboard.writeText(fullText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      {/* Header */}
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-heading">
            Live transcription
          </h1>
          <p className="mt-1 text-sm text-muted">
            Speak naturally — your words are transcribed and saved in real time.
          </p>
        </div>
        <Link href="/history" className="link-brand text-sm">
          View history →
        </Link>
      </div>

      {/* Error banner */}
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-4 dark:border-red-900/50 dark:bg-red-950/40"
        >
          <div className="flex items-start gap-3">
            <svg
              viewBox="0 0 24 24"
              className="mt-0.5 h-5 w-5 shrink-0 text-red-500"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M12 9v4m0 4h.01M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
            </svg>
            <div className="min-w-0">
              <p className="text-sm font-semibold text-red-700 dark:text-red-300">
                {errorCode === "mic_denied"
                  ? "Microphone access denied"
                  : "Something went wrong"}
              </p>
              <p className="mt-0.5 text-sm text-red-600/90 dark:text-red-400/90">
                {error}
              </p>
              {errorCode === "mic_denied" && (
                <p className="mt-1 text-xs text-red-600/70 dark:text-red-400/70">
                  Tip: click the microphone icon in your browser&apos;s address
                  bar and select “Allow”, then try again.
                </p>
              )}
            </div>
            <button
              onClick={reset}
              className="ml-auto shrink-0 text-sm font-medium text-red-600 underline-offset-2 hover:underline dark:text-red-400"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* Session ended summary */}
      {status === "ended" && (
        <div className="card animate-fade-in border-brand-200 dark:border-brand-900/60">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold text-heading">
                Session complete
              </h2>
              <p className="mt-0.5 text-sm text-muted">
                {sessionResult
                  ? `${sessionResult.durationSeconds.toFixed(1)}s of audio transcribed in ${sessionResult.language}.`
                  : "Session closed."}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button onClick={handleCopy} className="btn-secondary">
                {copied ? "Copied ✓" : "Copy transcript"}
              </button>
              {sessionResult?.transcriptionId ? (
                <Link
                  href="/history"
                  className="btn-secondary text-brand-600 dark:text-brand-400"
                >
                  View in history
                </Link>
              ) : null}
              <button
                onClick={() => {
                  reset();
                }}
                className="btn-primary"
              >
                Start new session
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Studio card */}
      <div className="card space-y-6">
        {/* Controls row */}
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          {/* Language selector */}
          <div className="flex items-center gap-2">
            <label
              htmlFor="language"
              className="text-sm font-medium text-surface-800 dark:text-surface-200"
            >
              Language
            </label>
            <select
              id="language"
              value={language}
              disabled={recording || busy}
              onChange={(e) =>
                setLanguage(e.target.value as TranscriptionLanguage)
              }
              className="input-field w-auto"
              title={
                LANGUAGES.find((l) => l.value === language)?.hint ?? ""
              }
            >
              {LANGUAGES.map((l) => (
                <option key={l.value} value={l.value}>
                  {l.label}
                </option>
              ))}
            </select>
          </div>

          {/* Timer */}
          <RecordingTimer seconds={elapsedSeconds} running={recording} />

          {/* Start / Stop */}
          <div className="flex items-center gap-2">
            {status === "idle" || status === "error" ? (
              <button
                onClick={() => void start(language)}
                disabled={busy}
                className="btn-primary px-6"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="h-4 w-4"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                >
                  <path d="M12 2a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM5 11v1a7 7 0 0 0 14 0v-1M12 18v4" />
                </svg>
                Start recording
              </button>
            ) : recording ? (
              <button
                onClick={stop}
                className="btn-danger px-6"
                data-testid="stop-button"
              >
                <span className="h-3 w-3 rounded-[3px] bg-current" />
                Stop & save
              </button>
            ) : (
              <button
                disabled
                className="btn-primary px-6"
                aria-busy="true"
              >
                <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />
                {status === "starting" ? "Connecting…" : "Finishing…"}
              </button>
            )}
          </div>
        </div>

        {/* Waveform */}
        <Waveform level={level} active={recording} />

        {/* Status strip */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
          <span className="flex items-center gap-1.5">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                recording
                  ? "bg-green-500"
                  : busy
                    ? "bg-yellow-500"
                    : "bg-surface-300 dark:bg-surface-700"
              }`}
            />
            {recording
              ? "Streaming to Gemini Live"
              : status === "starting"
                ? "Requesting microphone & connecting"
                : status === "stopping"
                  ? "Finalizing session"
                  : status === "ended"
                    ? "Session saved"
                    : status === "error"
                      ? "Session failed"
                      : "Ready"}
          </span>
          <span>{finals.length} finalized segments</span>
          <span>{fullText.split(/\s+/).filter(Boolean).length} words</span>
        </div>

        {/* Transcript */}
        <div className="flex flex-col">
          <TranscriptPanel
            finals={finals}
            partial={partial}
            recording={recording}
          />
        </div>

        {/* Footer actions */}
        {(recording || (status === "ended" && fullText)) && (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted">
              {recording
                ? "Your transcript saves automatically when you stop."
                : ""}
            </p>
            <button onClick={handleCopy} className="btn-secondary text-sm">
              {copied ? "Copied ✓" : "Copy transcript"}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
