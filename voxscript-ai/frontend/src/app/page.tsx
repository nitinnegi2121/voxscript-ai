import Link from "next/link";

import { Logo } from "@/components/Logo";
import { ThemeToggle } from "@/components/ThemeToggle";

const features = [
  {
    title: "Real-time transcription",
    description:
      "Stream your microphone and watch words appear as you speak — no waiting, no batch uploads.",
    icon: "M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z",
  },
  {
    title: "English · Hindi · Hinglish",
    description:
      "Switch languages mid-session. Mixed Hinglish speech is handled natively, not as a fallback.",
    icon: "M3 5h12M9 3v2m1.048 9.5A18.022 18.022 0 016.412 9m6.588 2.5A18.022 18.022 0 0118 9M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4",
  },
  {
    title: "Your archive, searchable",
    description:
      "Every session saves automatically. Search across transcripts, rename, and edit any time.",
    icon: "M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4",
  },
  {
    title: "Live waveform",
    description:
      "A real-time amplitude graph mirrors your voice so you always know the mic is picking you up.",
    icon: "M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4",
  },
];

export default function LandingPage() {
  return (
    <div className="relative min-h-screen overflow-hidden surface-base">
      {/* Ambient gradient */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 -top-40 h-[520px] bg-gradient-to-b from-brand-100/60 via-transparent to-transparent dark:from-brand-950/40"
      />

      {/* Nav */}
      <header className="relative mx-auto flex max-w-6xl items-center justify-between px-6 py-5">
        <Logo />
        <nav className="flex items-center gap-2">
          <ThemeToggle />
          <Link
            href="/login"
            className="rounded-lg px-3.5 py-2 text-sm font-medium transition"
            style={{ color: "var(--fg)" }}
          >
            Sign in
          </Link>
          <Link href="/register" className="btn-primary">
            Get started
          </Link>
        </nav>
      </header>

      {/* Hero */}
      <main className="relative mx-auto max-w-6xl px-6">
        <section className="py-20 text-center sm:py-28">
          <p className="mx-auto mb-4 w-fit rounded-full border border-brand-200 bg-brand-50 px-4 py-1.5 text-xs font-semibold tracking-wide text-brand-700 dark:border-brand-900 dark:bg-brand-950/60 dark:text-brand-300">
            Powered by Google Gemini Live
          </p>
          <h1 className="mx-auto max-w-3xl text-4xl font-bold tracking-tight text-heading sm:text-6xl">
            Speak in any language.
            <br />
            <span className="text-brand-600 dark:text-brand-400">
              Read it instantly.
            </span>
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-lg leading-relaxed text-muted">
            VoxScript AI transcribes your voice in real time — English, Hindi,
            or mixed Hinglish — and keeps every word in a searchable, editable
            archive you control.
          </p>
          <div className="mt-10 flex flex-col items-center justify-center gap-3 sm:flex-row">
            <Link
              href="/register"
              className="btn-primary px-6 py-3 text-base"
            >
              Start transcribing free
            </Link>
            <Link href="/login" className="btn-secondary px-6 py-3 text-base">
              I already have an account
            </Link>
          </div>
        </section>

        {/* Feature cards */}
        <section className="grid gap-6 pb-20 sm:grid-cols-2 lg:grid-cols-4">
          {features.map((f) => (
            <div key={f.title} className="card animate-fade-in">
              <span className="mb-4 inline-flex h-10 w-10 items-center justify-center rounded-lg bg-brand-50 text-brand-600 dark:bg-surface-800 dark:text-brand-400">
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
                  <path d={f.icon} />
                </svg>
              </span>
              <h3 className="mb-1.5 font-semibold text-heading">{f.title}</h3>
              <p className="text-sm leading-relaxed text-muted">
                {f.description}
              </p>
            </div>
          ))}
        </section>

        {/* Live demo strip */}
        <section className="pb-24">
          <div
            className="card text-left font-mono text-sm leading-7"
            style={{ background: "#0f172a", borderColor: "#1e293b" }}
          >
            <div className="mb-3 flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-red-400" />
              <span className="h-2.5 w-2.5 rounded-full bg-yellow-400" />
              <span className="h-2.5 w-2.5 rounded-full bg-green-400" />
              <span className="ml-2 text-xs" style={{ color: "#475569" }}>
                live-session · hinglish
              </span>
            </div>
            <p style={{ color: "#cbd5e1" }}>
              <span style={{ color: "#818cf8" }}>You:</span> Namaste everyone,
              aaj ka meeting start karte hain…
            </p>
            <p style={{ color: "#64748b" }}>
              <span style={{ color: "#6366f1", opacity: 0.7 }}>→</span>{" "}
              &ldquo;Namaste everyone, aaj ka meeting start karte hain…&rdquo;
              <span className="ml-1 inline-block h-4 w-0.5 translate-y-0.5 animate-pulse-ring bg-brand-400 align-middle" />
            </p>
          </div>
        </section>
      </main>

      <footer
        className="border-t"
        style={{
          borderColor: "var(--card-border)",
          background: "var(--card-bg)",
        }}
      >
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-6 py-8 text-sm text-muted sm:flex-row">
          <Logo />
          <p>Built with Next.js, FastAPI, and Gemini Live.</p>
        </div>
      </footer>
    </div>
  );
}
