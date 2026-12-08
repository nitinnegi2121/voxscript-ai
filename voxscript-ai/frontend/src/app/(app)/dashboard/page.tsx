"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { SkeletonCard } from "@/components/SkeletonCard";
import { transcriptionsApi } from "@/lib/api-client";

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const mins = Math.floor(seconds / 60);
  const secs = Math.round(seconds % 60);
  if (mins < 60) return `${mins}m ${secs}s`;
  const hours = Math.floor(mins / 60);
  return `${hours}h ${mins % 60}m`;
}

function StatCard({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint?: string;
}) {
  return (
    <div className="card animate-fade-in">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">
        {label}
      </p>
      <p className="mt-2 text-3xl font-bold tracking-tight text-heading">
        {value}
      </p>
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  );
}

export default function DashboardPage() {
  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["stats"],
    queryFn: () => transcriptionsApi.stats(),
  });

  return (
    <div className="mx-auto max-w-6xl space-y-8">
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-heading">
            Dashboard
          </h1>
          <p className="mt-1 text-sm text-muted">
            Your transcription activity at a glance.
          </p>
        </div>
        <Link href="/new" className="btn-primary w-fit">
          <svg
            viewBox="0 0 24 24"
            className="h-4 w-4"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
          >
            <path d="M12 4v16m8-8H4" />
          </svg>
          New session
        </Link>
      </div>

      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <SkeletonCard key={i} className="h-28" />
          ))}
        </div>
      ) : isError ? (
        <div
          className="card text-sm"
          style={{ borderColor: "#fca5a5", background: "#fef2f2", color: "#b91c1c" }}
        >
          Could not load your stats: {(error as Error).message}
        </div>
      ) : (
        <>
          {/* Stat cards */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Transcriptions"
              value={String(data?.total_transcriptions ?? 0)}
              hint="total sessions saved"
            />
            <StatCard
              label="Audio transcribed"
              value={formatDuration(data?.total_duration_seconds ?? 0)}
              hint="cumulative duration"
            />
            <StatCard
              label="Words captured"
              value={(data?.total_words ?? 0).toLocaleString()}
              hint="across all languages"
            />
            <StatCard
              label="Avg. session"
              value={formatDuration(data?.average_duration_seconds ?? 0)}
              hint="average recording length"
            />
          </div>

          {/* Language breakdown */}
          {data?.languages && data.languages.length > 0 && (
            <section>
              <h2 className="mb-3 text-sm font-semibold text-heading">
                Languages used
              </h2>
              <div className="card flex flex-wrap gap-3">
                {data.languages.map((l) => (
                  <span
                    key={l.language}
                    className="rounded-full bg-brand-50 px-4 py-1.5 text-sm font-medium text-brand-700 dark:bg-surface-800 dark:text-brand-300"
                  >
                    {l.language} · {l.count}
                  </span>
                ))}
              </div>
            </section>
          )}

          {/* Recent transcriptions */}
          <section>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-heading">
                Recent transcriptions
              </h2>
              <Link href="/history" className="link-brand text-sm">
                View all →
              </Link>
            </div>
            {data?.recent && data.recent.length > 0 ? (
              <ul className="space-y-3">
                {data.recent.map((t) => (
                  <li key={t.id} className="card animate-fade-in">
                    <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-center">
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-heading">
                          {t.title}
                        </p>
                        <p className="mt-0.5 truncate text-sm text-muted">
                          {t.content}
                        </p>
                      </div>
                      <div className="flex shrink-0 items-center gap-2 text-xs text-muted">
                        <span className="rounded-full bg-surface-100 px-2.5 py-1 font-medium dark:bg-surface-800">
                          {t.language}
                        </span>
                        <span>{formatDuration(t.duration_seconds)}</span>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="card flex flex-col items-center justify-center py-12 text-center">
                <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-50 text-brand-500 dark:bg-surface-800 dark:text-brand-400">
                  <svg
                    viewBox="0 0 24 24"
                    className="h-7 w-7"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.6"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M12 2a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM5 11v1a7 7 0 0 0 14 0v-1M12 18v4" />
                  </svg>
                </span>
                <p className="mt-4 font-medium text-heading">
                  No transcriptions yet
                </p>
                <p className="mt-1 text-sm text-muted">
                  Start your first live session — your words will appear here.
                </p>
                <Link href="/new" className="btn-primary mt-5">
                  Start transcribing
                </Link>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
