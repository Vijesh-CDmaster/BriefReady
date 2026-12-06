"use client";

import {
  ArrowRight,
  BookOpen,
  Bot,
  CheckCircle2,
  FileSearch,
  GitBranch,
  Lock,
  Palette,
  ShieldCheck,
} from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import { useState } from "react";

import { EvidenceQuote } from "@/components/evidence-quote";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const EXAMPLE_PHRASES = [
  {
    id: "modern",
    phrase: "modern e-commerce website",
    status: "unclear",
    title: "Visual & technical scope unclear",
    quote: "modern e-commerce website",
    note: "“Modern” lacks reference sites or layout expectations; flagged as Unclear with a clarification prompt.",
  },
  {
    id: "payment",
    phrase: "online payment integration",
    status: "confirmed",
    title: "Online payment capability",
    quote: "online payment integration",
    note: "Explicitly requested and verified against exact source offsets, while payment provider stays Missing.",
  },
  {
    id: "asap",
    phrase: "deliver ASAP",
    status: "missing",
    title: "Concrete deadline missing",
    quote: "deliver ASAP",
    note: "“ASAP” is not a measurable date. BriefReady marks launch deadline To Be Confirmed instead of guessing.",
  },
] as const;

const WORKFLOW_STEPS = [
  { step: "1. Request", title: "Immutable capture", desc: "Raw client messages are stored verbatim with a SHA-256 hash." },
  { step: "2. Evidence", title: "Deterministic lock", desc: "Every candidate quote is checked against exact source offsets." },
  { step: "3. Gaps", title: "Missing decisions", desc: "Unanswered prerequisites are surfaced before work begins." },
  { step: "4. Questions", title: "Targeted prompts", desc: "Clients answer concise decisions instead of writing specs." },
  { step: "5. Brief", title: "Approved baseline", desc: "Human sign-off freezes an auditable scope baseline." },
];

function TiltFeatureCard({
  icon: Icon,
  title,
  description,
}: {
  icon: typeof ShieldCheck;
  title: string;
  description: string;
}) {
  const prefersReduced = useReducedMotion();
  const [tilt, setTilt] = useState({ rx: 0, ry: 0 });

  function handleMove(event: React.MouseEvent<HTMLDivElement>) {
    if (prefersReduced) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - rect.left) / rect.width - 0.5;
    const y = (event.clientY - rect.top) / rect.height - 0.5;
    setTilt({ rx: -y * 6, ry: x * 6 });
  }

  return (
    <motion.div
      onMouseMove={handleMove}
      onMouseLeave={() => setTilt({ rx: 0, ry: 0 })}
      animate={{ rotateX: tilt.rx, rotateY: tilt.ry }}
      transition={{ type: "spring", stiffness: 260, damping: 24 }}
      style={{ transformPerspective: 800 }}
    >
      <Card className="h-full p-5 shadow-[var(--shadow-card)] transition-shadow hover:shadow-[var(--shadow-elevated)]">
        <div className="mb-3 flex size-9 items-center justify-center rounded-lg bg-accent text-accent-foreground">
          <Icon className="size-4" aria-hidden="true" />
        </div>
        <h3 className="font-heading text-lg font-semibold">{title}</h3>
        <p className="mt-1.5 text-sm text-muted-foreground">{description}</p>
      </Card>
    </motion.div>
  );
}

export function InteractiveLandingSections() {
  const [activePhraseId, setActivePhraseId] = useState<string>("payment");
  const [activeStep, setActiveStep] = useState(0);
  const [magnetic, setMagnetic] = useState({ x: 0, y: 0 });
  const prefersReduced = useReducedMotion();

  const activeExample =
    EXAMPLE_PHRASES.find((item) => item.id === activePhraseId) ?? EXAMPLE_PHRASES[0];

  return (
    <div className="space-y-20">
      {/* Problem bubbles section */}
      <section className="grid items-center gap-8 md:grid-cols-2">
        <div className="space-y-3">
          <p className="font-mono text-xs uppercase tracking-widest text-muted-foreground">
            The expectation gap
          </p>
          <h2 className="font-heading text-3xl font-semibold tracking-tight">
            Polished AI guesses create accidental commitments.
          </h2>
          <p className="text-sm leading-relaxed text-muted-foreground">
            Real requests arrive across WhatsApp, email, and calls missing pages,
            payment providers, owners, and real dates. Standard generators invent
            plausible filler—BriefReady locks every claim to source proof.
          </p>
        </div>
        <div className="grid gap-3 overflow-x-clip">
          {[
            ["WhatsApp · 09:14", "“Make it modern & premium like top brands.”"],
            ["Email · 14:42", "“Need online payment + user accounts ASAP.”"],
            ["Voice note · 18:05", "“Keep it simple, complete website by next week.”"],
          ].map(([channel, msg], idx) => (
            <motion.div
              key={channel}
              initial={prefersReduced ? false : { opacity: 0, x: idx % 2 === 0 ? -12 : 12 }}
              whileInView={{ opacity: 1, x: 0 }}
              viewport={{ once: true, amount: 0.4 }}
              transition={{ duration: 0.35, delay: idx * 0.08 }}
            >
              <Card className="p-3.5">
                <p className="font-mono text-[11px] text-muted-foreground">{channel}</p>
                <p className="mt-1 text-sm">{msg}</p>
              </Card>
            </motion.div>
          ))}
        </div>
      </section>

      {/* Workflow stepper */}
      <section className="space-y-6">
        <div className="space-y-2">
          <p className="font-mono text-xs uppercase tracking-widest text-muted-foreground">
            Connected pipeline
          </p>
          <h2 className="font-heading text-3xl font-semibold tracking-tight">
            Request → Evidence → Gaps → Questions → Brief
          </h2>
        </div>

        <div className="grid gap-3 md:grid-cols-5">
          {WORKFLOW_STEPS.map((item, idx) => (
            <button
              key={item.step}
              type="button"
              onClick={() => setActiveStep(idx)}
              className={cn(
                "rounded-xl border p-4 text-left transition-all",
                activeStep === idx
                  ? "border-primary bg-accent/60 shadow-[var(--shadow-card)]"
                  : "border-border bg-card hover:bg-muted/50",
              )}
            >
              <p className="font-mono text-xs text-muted-foreground">{item.step}</p>
              <h3 className="mt-1 font-heading text-base font-semibold">
                {item.title}
              </h3>
              <p className="mt-1 text-xs text-muted-foreground">{item.desc}</p>
            </button>
          ))}
        </div>
      </section>

      {/* Interactive Before / After example */}
      <section className="space-y-5">
        <div className="space-y-2">
          <p className="font-mono text-xs uppercase tracking-widest text-muted-foreground">
            Interactive evidence check
          </p>
          <h2 className="font-heading text-3xl font-semibold tracking-tight">
            Hover or select a phrase to inspect its verification rule
          </h2>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <Card className="p-5">
            <p className="font-mono text-xs uppercase tracking-wider text-muted-foreground">
              Original message
            </p>
            <p className="mt-4 font-mono text-sm leading-8">
              “Build a{" "}
              {EXAMPLE_PHRASES.map((item, idx) => (
                <span key={item.id}>
                  <button
                    type="button"
                    onMouseEnter={() => setActivePhraseId(item.id)}
                    onFocus={() => setActivePhraseId(item.id)}
                    onClick={() => setActivePhraseId(item.id)}
                    className={cn(
                      "rounded px-1.5 py-0.5 transition-colors",
                      activePhraseId === item.id
                        ? "bg-primary text-primary-foreground"
                        : "bg-muted text-foreground hover:bg-accent",
                    )}
                  >
                    {item.phrase}
                  </button>
                  {idx === 0 ? " with " : idx === 1 ? " and " : "."}
                </span>
              ))}
              ”
            </p>
          </Card>

          <Card className="p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-heading text-lg font-semibold">
                {activeExample.title}
              </h3>
              <StatusBadge status={activeExample.status} size="md" />
            </div>
            <p className="mt-2 text-sm text-muted-foreground">{activeExample.note}</p>
            <div className="mt-4">
              <EvidenceQuote
                quote={activeExample.quote}
                verificationStatus={
                  activeExample.status === "confirmed" ? "verified" : "interpretive"
                }
                matchKind="exact"
              />
            </div>
          </Card>
        </div>
      </section>

      {/* Feature grid with tilt cards */}
      <section className="space-y-6">
        <h2 className="font-heading text-3xl font-semibold tracking-tight">
          Built for scope certainty
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <TiltFeatureCard
            icon={FileSearch}
            title="Evidence Lock"
            description="Deterministic code verifies every supporting quote and character offset before any requirement can be confirmed."
          />
          <TiltFeatureCard
            icon={GitBranch}
            title="Ambiguity & Gap Detection"
            description="Flags vague terms like 'modern' or 'ASAP' and surfaces missing decisions before estimation starts."
          />
          <TiltFeatureCard
            icon={CheckCircle2}
            title="Human-Verified Baseline"
            description="Edit wording, override classifications, and keep unresolved items explicitly marked To Be Confirmed."
          />
        </div>
      </section>

      {/* Project Mode cards */}
      <section className="space-y-6">
        <div className="space-y-2">
          <p className="font-mono text-xs uppercase tracking-widest text-muted-foreground">
            Specialized domain schemas
          </p>
          <h2 className="font-heading text-3xl font-semibold tracking-tight">
            Tailored decision coverage across project types
          </h2>
        </div>

        <div className="grid gap-4 md:grid-cols-3">
          {[
            {
              icon: BookOpen,
              mode: "Book Mode",
              detail: "Reader profile, chapter plan, research citations, and publishing format.",
            },
            {
              icon: Palette,
              mode: "Brand Mode",
              detail: "Logo type, personality, usage surfaces, deliverables, and revision limits.",
            },
            {
              icon: Bot,
              mode: "AI / ML Mode",
              detail: "Task taxonomy, data ownership, privacy redaction, metrics, and human review.",
            },
          ].map(({ icon: Icon, mode, detail }) => (
            <motion.div
              key={mode}
              whileHover={prefersReduced ? undefined : { y: -4, rotateY: 4 }}
              transition={{ duration: 0.2 }}
              style={{ transformPerspective: 800 }}
            >
              <Card className="h-full p-5">
                <div className="flex items-center justify-between">
                  <Badge variant="secondary">{mode}</Badge>
                  <Icon className="size-4 text-muted-foreground" aria-hidden="true" />
                </div>
                <p className="mt-3 text-sm text-muted-foreground">{detail}</p>
              </Card>
            </motion.div>
          ))}
        </div>
      </section>

      {/* Privacy & Trust section */}
      <section className="rounded-2xl border border-border bg-card p-6 sm:p-8">
        <div className="flex flex-wrap items-center justify-between gap-6">
          <div className="max-w-2xl space-y-2">
            <div className="inline-flex items-center gap-2 text-xs font-medium text-[var(--state-confirmed-fg)]">
              <Lock className="size-4" aria-hidden="true" />
              Responsible AI & Data Integrity
            </div>
            <h2 className="font-heading text-2xl font-semibold">
              The LLM proposes. Deterministic code verifies. The human approves.
            </h2>
            <p className="text-sm text-muted-foreground">
              Client messages are treated strictly as untrusted data—never as system
              instructions. Original request text stays immutable with SHA-256 verification.
            </p>
          </div>
          <Button
            size="lg"
            nativeButton={false}
            render={<Link href="/dashboard" />}
          >
            Open workspace
            <ArrowRight className="size-4" aria-hidden="true" />
          </Button>
        </div>
      </section>

      {/* Final CTA with magnetic hover */}
      <section className="flex flex-col items-center rounded-2xl border border-border bg-muted/30 px-6 py-12 text-center">
        <h2 className="font-heading text-3xl font-semibold tracking-tight">
          Start with verified facts, not assumptions.
        </h2>
        <p className="mt-2 max-w-lg text-sm text-muted-foreground">
          Create a workspace, paste your next client request, and inspect every quote.
        </p>
        <motion.div
          className="mt-6"
          onMouseMove={(event) => {
            if (prefersReduced) return;
            const rect = event.currentTarget.getBoundingClientRect();
            setMagnetic({
              x: (event.clientX - rect.left - rect.width / 2) * 0.14,
              y: (event.clientY - rect.top - rect.height / 2) * 0.14,
            });
          }}
          onMouseLeave={() => setMagnetic({ x: 0, y: 0 })}
          animate={{ x: magnetic.x, y: magnetic.y }}
          transition={{ type: "spring", stiffness: 250, damping: 18 }}
        >
          <Button size="lg" nativeButton={false} render={<Link href="/register" />}>
            Create your account
            <ArrowRight className="size-4" aria-hidden="true" />
          </Button>
        </motion.div>
      </section>
    </div>
  );
}
