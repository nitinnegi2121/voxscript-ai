import type { Metadata } from "next";

import { ThemeToggle, themeInitScript } from "@/components/ThemeToggle";

import { Providers } from "./providers";

import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "VoxScript AI",
    template: "%s · VoxScript AI",
  },
  description:
    "Real-time multilingual speech-to-text. English, Hindi, and Hinglish transcription powered by Gemini Live.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body className="min-h-screen antialiased" style={{ background: "var(--bg)", color: "var(--fg)" }}>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
