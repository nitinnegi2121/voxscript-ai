import Link from "next/link";

import { clsx } from "clsx";

export function Logo({
  className,
  showText = true,
}: {
  className?: string;
  showText?: boolean;
}) {
  return (
    <Link
      href="/"
      className={clsx("inline-flex items-center gap-2", className)}
      aria-label="VoxScript AI home"
    >
      <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-brand-700 text-white shadow-sm">
        {/* Simple waveform mark */}
        <svg
          viewBox="0 0 24 24"
          className="h-5 w-5"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinecap="round"
          aria-hidden="true"
        >
          <path d="M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4" />
        </svg>
      </span>
      {showText && (
        <span className="text-lg font-bold tracking-tight text-surface-900 dark:text-surface-50">
          VoxScript<span className="text-brand-600 dark:text-brand-400"> AI</span>
        </span>
      )}
    </Link>
  );
}
