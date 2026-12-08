"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Logo } from "@/components/Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useAuthStore } from "@/store/auth";

export function AuthCard({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  const router = useRouter();
  const token = useAuthStore((s) => s.token);

  // If the user is already authenticated, skip the auth page.
  useEffect(() => {
    if (token) router.replace("/dashboard");
  }, [token, router]);

  return (
    <div className="relative flex min-h-screen items-center justify-center px-4 py-12 surface-base">
      {/* Ambient gradient */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 h-96 bg-gradient-to-b from-brand-100/50 via-transparent to-transparent dark:from-brand-950/30"
      />

      {/* Theme toggle */}
      <div className="fixed right-4 top-4">
        <ThemeToggle />
      </div>

      <div className="relative w-full max-w-md">
        <div className="mb-8 flex justify-center">
          <Logo />
        </div>
        <div className="card animate-fade-in">
          <h1 className="text-xl font-bold tracking-tight text-heading">
            {title}
          </h1>
          <p className="mb-6 mt-1 text-sm text-muted">{subtitle}</p>
          {children}
        </div>
        {footer && (
          <p className="mt-6 text-center text-sm text-muted">{footer}</p>
        )}
      </div>
    </div>
  );
}

export function AuthFooterLink({
  question,
  href,
  linkText,
}: {
  question: string;
  href: string;
  linkText: string;
}) {
  return (
    <>
      {question}{" "}
      <Link href={href} className="link-brand">
        {linkText}
      </Link>
    </>
  );
}
