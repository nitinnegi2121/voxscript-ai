"use client";

import { useEffect, useRef } from "react";

interface WaveformProps {
  /** Current audio level from the server (0..1). */
  level: number;
  /** Whether audio is currently flowing. */
  active: boolean;
  /** Number of bars to render. */
  bars?: number;
}

/**
 * Live waveform driven by the server's audio_level events.
 * Each bar is a smoothed, decaying sample of the recent level with a
 * deterministic per-bar jitter so quiet speech still reads as motion.
 */
export function Waveform({ level, active, bars = 32 }: WaveformProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const levelsRef = useRef<number[]>(new Array(bars).fill(0));
  const targetRef = useRef(0);
  const rafRef = useRef<number | null>(null);

  useEffect(() => {
    targetRef.current = active ? Math.min(1, Math.max(0, level)) : 0;
  }, [level, active]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;

    const resize = () => {
      const { clientWidth: w, clientHeight: h } = canvas;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    };
    resize();
    window.addEventListener("resize", resize);

    const draw = () => {
      const w = canvas.width;
      const h = canvas.height;
      const levels = levelsRef.current;
      const target = targetRef.current;

      // Shift history left; new sample on the right.
      levels.shift();
      const jitter = (Math.random() - 0.5) * 0.35;
      const sample = Math.max(
        0,
        Math.min(1, target * (0.8 + Math.random() * 0.4) + jitter * target),
      );
      levels.push(active ? sample : 0);

      ctx.clearRect(0, 0, w, h);

      const n = levels.length;
      const gap = 4 * dpr;
      const barWidth = Math.max(2 * dpr, w / n - gap);
      const midY = h / 2;

      for (let i = 0; i < n; i++) {
        const v = levels[i];
        // Taper: bars at the edges are shorter for a rounded envelope.
        const edgeFactor = Math.sin((Math.PI * (i + 0.5)) / n) * 0.5 + 0.5;
        const barHeight = Math.max(3 * dpr, v * h * 0.85 * edgeFactor);
        const x = i * (barWidth + gap);
        const y = midY - barHeight / 2;

        const alpha = 0.25 + v * 0.75;
        if (v > 0.55) {
          ctx.fillStyle = `rgba(99, 102, 241, ${alpha})`; // brand-500
        } else {
          ctx.fillStyle = `rgba(129, 140, 248, ${alpha * 0.8})`; // brand-400
        }
        ctx.beginPath();
        ctx.roundRect(x, y, barWidth, barHeight, barWidth / 2);
        ctx.fill();
      }

      rafRef.current = requestAnimationFrame(draw);
    };

    rafRef.current = requestAnimationFrame(draw);

    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      window.removeEventListener("resize", resize);
    };
  }, [active, bars]);

  return (
    <div
      className="relative h-28 w-full overflow-hidden rounded-xl border border-surface-200 bg-surface-50
                 dark:border-surface-800 dark:bg-surface-900/60"
      role="img"
      aria-label={active ? "Live audio level" : "Audio idle"}
    >
      <canvas ref={canvasRef} className="h-full w-full" />
      {!active && (
        <div className="absolute inset-0 flex items-center justify-center">
          <span className="text-xs font-medium text-muted">
            Waveform appears when you start speaking
          </span>
        </div>
      )}
    </div>
  );
}
