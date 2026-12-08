"use client";

import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { SkeletonRow } from "@/components/SkeletonCard";
import { transcriptionsApi } from "@/lib/api-client";
import type { TranscriptionResponse } from "@/types/api";

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const mins = Math.floor(seconds / 60);
  return `${mins}m ${Math.round(seconds % 60)}s`;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function HistoryItem({
  item,
  onDelete,
}: {
  item: TranscriptionResponse;
  onDelete: (id: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState(item.title);
  const [saving, setSaving] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const saveTitle = async () => {
    if (title.trim() === item.title || !title.trim()) {
      setEditing(false);
      setTitle(item.title);
      return;
    }
    setSaving(true);
    try {
      await transcriptionsApi.update(item.id, { title: title.trim() });
    } catch {
      setTitle(item.title);
    } finally {
      setSaving(false);
      setEditing(false);
    }
  };

  return (
    <li className="card animate-fade-in flex flex-col gap-3 sm:flex-row sm:items-start">
      <div className="min-w-0 flex-1">
        {editing ? (
          <div className="flex items-center gap-2">
            <input
              autoFocus
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void saveTitle();
                if (e.key === "Escape") {
                  setTitle(item.title);
                  setEditing(false);
                }
              }}
              className="input-field py-1.5 text-sm"
            />
            <button
              onClick={() => void saveTitle()}
              disabled={saving}
              className="btn-primary py-1.5 text-xs"
            >
              {saving ? "Saving…" : "Save"}
            </button>
            <button
              onClick={() => {
                setTitle(item.title);
                setEditing(false);
              }}
              className="btn-secondary py-1.5 text-xs"
            >
              Cancel
            </button>
          </div>
        ) : (
          <button
            onClick={() => setEditing(true)}
            className="group flex items-center gap-1.5 text-left"
            aria-label={`Rename ${item.title}`}
          >
            <p className="truncate font-semibold text-heading group-hover:text-brand-600 dark:group-hover:text-brand-400">
              {title}
            </p>
            <svg
              viewBox="0 0 24 24"
              className="h-3.5 w-3.5 shrink-0 text-muted opacity-0 transition group-hover:opacity-100"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" />
              <path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" />
            </svg>
          </button>
        )}
        <p className="mt-1 line-clamp-2 text-sm text-muted">{item.content}</p>
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-2 text-xs text-muted sm:flex-col sm:items-end sm:gap-1">
        <span className="rounded-full bg-surface-100 px-2.5 py-1 font-medium dark:bg-surface-800">
          {item.language}
        </span>
        <span>{formatDuration(item.duration_seconds)}</span>
        <span>{formatDate(item.created_at)}</span>
        <div className="mt-1 flex items-center gap-1.5">
          {confirmDelete ? (
            <>
              <span className="text-red-500 dark:text-red-400">Delete?</span>
              <button
                onClick={() => onDelete(item.id)}
                className="font-semibold text-red-600 dark:text-red-400"
              >
                Yes
              </button>
              <button
                onClick={() => setConfirmDelete(false)}
                className="font-medium text-muted"
              >
                No
              </button>
            </>
          ) : (
            <button
              onClick={() => setConfirmDelete(true)}
              aria-label="Delete transcription"
              className="rounded p-0.5 text-muted transition hover:text-red-500 dark:hover:text-red-400"
            >
              <svg
                viewBox="0 0 24 24"
                className="h-4 w-4"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6" />
              </svg>
            </button>
          )}
        </div>
      </div>
    </li>
  );
}

export default function HistoryPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [page, setPage] = useState(1);

  // Simple 350ms debounce
  const handleSearch = (val: string) => {
    setSearch(val);
    setPage(1);
    clearTimeout((handleSearch as unknown as { _t: ReturnType<typeof setTimeout> })._t);
    (handleSearch as unknown as { _t: ReturnType<typeof setTimeout> })._t = setTimeout(
      () => setDebouncedSearch(val),
      350,
    );
  };

  const { data, isLoading, isError, error, isFetching } = useQuery({
    queryKey: ["transcriptions", page, debouncedSearch],
    queryFn: () =>
      transcriptionsApi.list({
        page,
        page_size: 20,
        search: debouncedSearch || undefined,
        sort: "newest",
      }),
    placeholderData: (prev) => prev,
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => transcriptionsApi.delete(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["transcriptions"] });
      void qc.invalidateQueries({ queryKey: ["stats"] });
    },
  });

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {/* Header */}
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-heading">
            Transcription history
          </h1>
          <p className="mt-1 text-sm text-muted">
            {data
              ? `${data.total} total transcription${data.total !== 1 ? "s" : ""}`
              : "Loading…"}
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

      {/* Search */}
      <div className="relative max-w-sm">
        <svg
          viewBox="0 0 24 24"
          className="absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <circle cx="11" cy="11" r="8" />
          <path d="m21 21-4.35-4.35" />
        </svg>
        <input
          type="search"
          placeholder="Search title or content…"
          value={search}
          onChange={(e) => handleSearch(e.target.value)}
          className="input-field pl-10"
          aria-label="Search transcriptions"
        />
        {isFetching && (
          <span className="absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
        )}
      </div>

      {/* Delete error */}
      {deleteMutation.isError && (
        <p className="text-sm text-red-600 dark:text-red-400">
          Delete failed: {(deleteMutation.error as Error).message}
        </p>
      )}

      {/* List */}
      {isLoading ? (
        <ul className="space-y-3">
          {[0, 1, 2, 3].map((i) => (
            <SkeletonRow key={i} />
          ))}
        </ul>
      ) : isError ? (
        <div className="card text-sm text-red-700 dark:text-red-300">
          {(error as Error).message}
        </div>
      ) : data?.items.length === 0 ? (
        <div className="card flex flex-col items-center py-16 text-center">
          <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-50 text-brand-500 dark:bg-surface-800 dark:text-brand-400">
            <svg
              viewBox="0 0 24 24"
              className="h-7 w-7"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
            >
              <path d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4" />
            </svg>
          </span>
          <p className="mt-4 font-medium text-heading">
            {debouncedSearch ? "No results match your search" : "Nothing here yet"}
          </p>
          <p className="mt-1 text-sm text-muted">
            {debouncedSearch
              ? "Try a different keyword."
              : "Complete a live session and your transcripts will appear."}
          </p>
          {!debouncedSearch && (
            <Link href="/new" className="btn-primary mt-5">
              Start a session
            </Link>
          )}
        </div>
      ) : (
        <>
          <ul className="space-y-3">
            {data?.items.map((t) => (
              <HistoryItem
                key={t.id}
                item={t}
                onDelete={(id) => deleteMutation.mutate(id)}
              />
            ))}
          </ul>

          {/* Pagination */}
          {data && data.total_pages > 1 && (
            <div className="flex items-center justify-center gap-3 pt-2">
              <button
                disabled={page === 1}
                onClick={() => setPage((p) => p - 1)}
                className="btn-secondary text-xs"
              >
                ← Previous
              </button>
              <span className="text-sm text-muted">
                Page {page} of {data.total_pages}
              </span>
              <button
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="btn-secondary text-xs"
              >
                Next →
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
