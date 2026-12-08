"use client";

import { clsx } from "clsx";

export function formatDuration(totalSeconds: number): string {
  const h = Math.floor(totalSeconds / 3600);
  const m = Math.floor((totalSeconds % 3600) / 60);
  const s = totalSeconds % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(s).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export function RecordingTimer({
  seconds,
  running,
}: {
  seconds: number;
  running: boolean;
}) {
  return (
    <div className="flex items-center gap-2.5" aria-live="off">
      {running && (
        <span className="relative flex h-2.5 w-2.5">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-red-400 opacity-75" />
          <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-red-500" />
        </span>
      )}
      <span
        className={clsx(
          "font-mono text-2xl font-semibold tabular-nums",
          running
            ? "text-red-600 dark:text-red-400"
            : "text-surface-800 dark:text-surface-300",
        )}
        data-testid="recording-timer"
      >
        {formatDuration(seconds)}
      </span>
    </div>
  );
}
