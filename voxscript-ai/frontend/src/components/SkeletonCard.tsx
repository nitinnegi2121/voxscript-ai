export function SkeletonCard({ className = "" }: { className?: string }) {
  return (
    <div
      className={`card animate-pulse ${className}`}
      aria-hidden="true"
      style={{ background: "var(--card-bg)" }}
    >
      <div className="h-3 w-24 rounded-full bg-surface-200 dark:bg-surface-700" />
      <div className="mt-3 h-7 w-16 rounded-lg bg-surface-200 dark:bg-surface-700" />
      <div className="mt-2 h-3 w-32 rounded-full bg-surface-100 dark:bg-surface-800" />
    </div>
  );
}

export function SkeletonRow() {
  return (
    <div
      className="card animate-pulse flex items-center gap-4"
      aria-hidden="true"
      style={{ background: "var(--card-bg)" }}
    >
      <div className="flex-1 space-y-2">
        <div className="h-3.5 w-48 rounded bg-surface-200 dark:bg-surface-700" />
        <div className="h-3 w-72 rounded bg-surface-100 dark:bg-surface-800" />
      </div>
      <div className="h-6 w-16 rounded-full bg-surface-100 dark:bg-surface-800" />
    </div>
  );
}
