"use client";

import { useEffect, useRef } from "react";

import { clsx } from "clsx";

interface TranscriptPanelProps {
  finals: string[];
  partial: string;
  recording: boolean;
}

/**
 * Auto-scrolling transcript view: finalized segments stack, the live
 * partial renders below them in a lighter style with a blinking caret.
 */
export function TranscriptPanel({
  finals,
  partial,
  recording,
}: TranscriptPanelProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const hasContent = finals.length > 0 || partial.length > 0;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [finals.length, partial]);

  return (
    <div
      className="flex-1 overflow-y-auto rounded-xl border border-surface-200 bg-white p-5
                 dark:border-surface-800 dark:bg-surface-900"
      aria-live="polite"
    >
      {!hasContent ? (
        <div className="flex h-full min-h-[220px] flex-col items-center justify-center text-center">
          <span className="flex h-12 w-12 items-center justify-center rounded-full bg-brand-50 text-brand-500 dark:bg-surface-800">
            <svg
              viewBox="0 0 24 24"
              className="h-6 w-6"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M8 12h8M8 8h5M8 16h10M4 5h2v14H4zM18 5h2v14h-2z" />
            </svg>
          </span>
          <p className="mt-3 text-sm font-medium text-surface-900 dark:text-surface-100">
            {recording ? "Listening…" : "Your transcript will appear here"}
          </p>
          <p className="mt-1 text-xs text-muted">
            {recording
              ? "Speak in English, Hindi, or mixed Hinglish."
              : "Start a session and speak naturally — words appear in real time."}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {finals.map((t, i) => (
            <p
              key={i}
              className="animate-fade-in text-[15px] leading-7 text-surface-900 dark:text-surface-100"
            >
              {t}
            </p>
          ))}
          {partial && (
            <p
              className={clsx(
                "text-[15px] leading-7 text-surface-800/50 dark:text-surface-300/50",
                "italic",
              )}
            >
              {partial}
              <span className="ml-1 inline-block h-4 w-0.5 translate-y-0.5 animate-pulse-ring bg-brand-500 align-middle" />
            </p>
          )}
          <div ref={bottomRef} />
        </div>
      )}
    </div>
  );
}
