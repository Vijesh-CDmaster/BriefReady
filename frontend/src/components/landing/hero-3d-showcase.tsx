"use client";

import { ArrowRight, ShieldCheck } from "lucide-react";
import { useReducedMotion } from "motion/react";
import dynamic from "next/dynamic";
import { useState, useSyncExternalStore } from "react";

import { StatusBadge } from "@/components/status-badge";
import { Card } from "@/components/ui/card";

const Hero3DCanvas = dynamic(() => import("./hero-3d-canvas"), {
  ssr: false,
  loading: () => (
    <div className="h-full w-full animate-pulse rounded-2xl bg-muted/40" />
  ),
});

function subscribeMedia(callback: () => void) {
  if (typeof window === "undefined") return () => {};
  const mq = window.matchMedia("(min-width: 768px)");
  mq.addEventListener("change", callback);
  return () => mq.removeEventListener("change", callback);
}

function getDesktopSnapshot() {
  if (typeof window === "undefined") return false;
  const nav = navigator as Navigator & { connection?: { saveData?: boolean } };
  if (nav.connection?.saveData) return false;
  return window.matchMedia("(min-width: 768px)").matches;
}

export function Hero3DShowcase() {
  const [aligned, setAligned] = useState(false);
  const prefersReduced = useReducedMotion();
  const isDesktop = useSyncExternalStore(
    subscribeMedia,
    getDesktopSnapshot,
    () => false,
  );
  const enable3D = isDesktop && !prefersReduced;

  return (
    <div
      onMouseEnter={() => setAligned(true)}
      onMouseLeave={() => setAligned(false)}
      className="relative overflow-hidden rounded-2xl border border-border bg-gradient-to-br from-card via-muted/30 to-accent/30 p-5 shadow-[var(--shadow-elevated)]"
    >
      <div className="mb-3 flex items-center justify-between text-xs text-muted-foreground">
        <span className="font-mono uppercase tracking-wider">
          Vague in → Verified out
        </span>
        <span className="inline-flex items-center gap-1 font-medium text-foreground">
          <ShieldCheck className="size-3.5 text-[var(--state-confirmed-fg)]" aria-hidden="true" />
          {aligned ? "Quotes locked" : "Hover to snap & verify"}
        </span>
      </div>

      <div className="relative h-72 w-full sm:h-80">
        {enable3D ? (
          <div className="absolute inset-0">
            <Hero3DCanvas aligned={aligned} />
          </div>
        ) : null}

        {/* Accessible foreground overlay cards (also serves as mobile & reduced-motion fallback) */}
        <div className="relative z-10 grid h-full grid-cols-1 items-center gap-4 sm:grid-cols-[1fr_auto_1fr]">
          <Card className="bg-[var(--surface-glass)] p-3.5 backdrop-blur-md">
            <p className="font-mono text-[11px] uppercase tracking-wider text-muted-foreground">
              Raw client message
            </p>
            <p className="mt-2 font-mono text-xs leading-relaxed">
              &ldquo;Build a{" "}
              <mark className="rounded bg-[var(--state-unclear-mark)] px-1 text-[var(--state-unclear-fg)]">
                modern
              </mark>{" "}
              store with{" "}
              <mark className="rounded bg-[var(--state-confirmed-mark)] px-1 text-[var(--state-confirmed-fg)]">
                online payment
              </mark>{" "}
              <mark className="rounded bg-[var(--state-unclear-mark)] px-1 text-[var(--state-unclear-fg)]">
                ASAP
              </mark>
              .&rdquo;
            </p>
          </Card>

          <div className="hidden items-center justify-center sm:flex">
            <span className="flex size-8 items-center justify-center rounded-full border border-border bg-card shadow-xs">
              <ArrowRight className="size-4 text-muted-foreground" aria-hidden="true" />
            </span>
          </div>

          <div className="space-y-2">
            <Card className="bg-[var(--surface-glass)] p-2.5 backdrop-blur-md">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium">Online payment</span>
                <StatusBadge status="confirmed" />
              </div>
            </Card>
            <Card className="bg-[var(--surface-glass)] p-2.5 backdrop-blur-md">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium">“Modern” / “ASAP”</span>
                <StatusBadge status="unclear" />
              </div>
            </Card>
            <Card className="bg-[var(--surface-glass)] p-2.5 backdrop-blur-md">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium">Payment provider</span>
                <StatusBadge status="missing" />
              </div>
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
}
