"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Logo } from "@/components/Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useAuthStore } from "@/store/auth";

const navItems = [
  {
    href: "/dashboard",
    label: "Dashboard",
    icon: "M3 12l2.25-2.25M3 12l2.25 2.25M3 12h13.5m0 0l-3-3m3 3l-3 3M21 5.25v13.5",
    exact: true,
  },
  {
    href: "/new",
    label: "New session",
    icon: "M12 4v16m8-8H4",
  },
  {
    href: "/history",
    label: "History",
    icon: "M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4",
  },
];

export default function AppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [mounted, setMounted] = useState(false);

  const token = useAuthStore((s) => s.token);
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);

  useEffect(() => setMounted(true), []);
  useEffect(() => {
    if (mounted && !token) router.replace("/login");
  }, [mounted, token, router]);

  const handleLogout = () => {
    logout();
    router.replace("/login");
  };

  if (!mounted || !token) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <div className="flex items-center gap-3 text-muted">
          <span className="h-5 w-5 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
          <span className="text-sm font-medium">Loading your workspace…</span>
        </div>
      </div>
    );
  }

  return (
    <div className="flex min-h-screen surface-base">
      {/* Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-60 flex-col border-r border-surface-200 bg-white lg:flex dark:border-surface-800 dark:bg-surface-900">
        <div className="px-5 py-5">
          <Logo />
        </div>
        <nav className="flex-1 space-y-1 px-3" aria-label="Primary">
          {navItems.map((item) => {
            const active = item.exact
              ? pathname === item.href
              : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                  active
                    ? "bg-brand-50 text-brand-700 dark:bg-surface-800 dark:text-brand-300"
                    : "text-surface-800/70 hover:bg-surface-100 hover:text-surface-900 dark:text-surface-300 dark:hover:bg-surface-800 dark:hover:text-surface-100"
                }`}
              >
                <svg
                  viewBox="0 0 24 24"
                  className="h-5 w-5"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d={item.icon} />
                </svg>
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="border-t border-surface-200 p-4 dark:border-surface-800">
          <p className="truncate text-sm font-medium text-heading">
            {user?.name ?? "…"}
          </p>
          <p className="truncate text-xs text-muted">{user?.email ?? ""}</p>
          <div className="mt-3 flex items-center gap-2">
            <ThemeToggle />
            <button
              onClick={handleLogout}
              className="btn-secondary flex-1 text-xs"
            >
              Sign out
            </button>
          </div>
        </div>
      </aside>

      {/* Page area */}
      <div className="flex min-h-screen flex-1 flex-col lg:pl-60">
        {/* Mobile header */}
        <header className="sticky top-0 z-10 flex items-center justify-between border-b border-surface-200 bg-white/80 px-4 py-3 backdrop-blur lg:hidden dark:border-surface-800 dark:bg-surface-900/80">
          <Logo />
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <nav className="flex items-center gap-1" aria-label="Primary mobile">
              {navItems.map((item) => {
                const active = item.exact
                  ? pathname === item.href
                  : pathname.startsWith(item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-label={item.label}
                    className={`rounded-lg p-2 ${
                      active
                        ? "bg-brand-50 text-brand-700 dark:bg-surface-800 dark:text-brand-300"
                        : "text-surface-800/70 dark:text-surface-300"
                    }`}
                  >
                    <svg
                      viewBox="0 0 24 24"
                      className="h-5 w-5"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d={item.icon} />
                    </svg>
                  </Link>
                );
              })}
            </nav>
            <button
              onClick={handleLogout}
              className="text-sm font-medium text-muted"
            >
              Sign out
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-10">{children}</main>
      </div>
    </div>
  );
}
