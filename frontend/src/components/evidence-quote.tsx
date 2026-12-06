import { ShieldAlert, ShieldCheck, ShieldQuestion, ShieldX } from "lucide-react";

import { cn } from "@/lib/utils";

interface EvidenceQuoteProps {
  quote: string;
  verificationStatus: "verified" | "interpretive" | "unverified" | "rejected" | string;
  matchKind?: string;
  charStart?: number | null;
  charEnd?: number | null;
  sourceId?: string;
  className?: string;
}

const VERIFICATION_META: Record<
  string,
  { label: string; icon: typeof ShieldCheck; badgeClass: string }
> = {
  verified: {
    label: "Verified quote",
    icon: ShieldCheck,
    badgeClass:
      "bg-[var(--state-confirmed-bg)] text-[var(--state-confirmed-fg)] border-[var(--state-confirmed-border)]",
  },
  interpretive: {
    label: "Interpretive quote",
    icon: ShieldAlert,
    badgeClass:
      "bg-[var(--state-unclear-bg)] text-[var(--state-unclear-fg)] border-[var(--state-unclear-border)]",
  },
  unverified: {
    label: "Unverified",
    icon: ShieldQuestion,
    badgeClass:
      "bg-[var(--state-missing-bg)] text-[var(--state-missing-fg)] border-[var(--state-missing-border)]",
  },
  rejected: {
    label: "Rejected",
    icon: ShieldX,
    badgeClass:
      "bg-[var(--state-rejected-bg)] text-[var(--state-rejected-fg)] border-[var(--state-rejected-border)]",
  },
};

export function EvidenceQuote({
  quote,
  verificationStatus,
  matchKind,
  charStart,
  charEnd,
  sourceId,
  className,
}: EvidenceQuoteProps) {
  const meta = VERIFICATION_META[verificationStatus] ?? VERIFICATION_META.unverified;
  const Icon = meta.icon;

  return (
    <figure
      className={cn(
        "rounded-lg border border-border bg-muted/40 p-3 text-sm",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium",
            meta.badgeClass,
          )}
        >
          <Icon className="size-3.5" aria-hidden="true" />
          {meta.label}
        </span>
        {matchKind ? (
          <span className="font-mono text-xs text-muted-foreground">
            match: {matchKind}
          </span>
        ) : null}
      </div>

      <blockquote className="mt-2 border-l-2 border-border pl-3 font-mono text-xs leading-relaxed text-foreground">
        “{quote}”
      </blockquote>

      {(charStart != null || charEnd != null || sourceId) && (
        <figcaption className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] text-muted-foreground">
          {charStart != null || charEnd != null ? (
            <span>
              offsets: {charStart ?? "—"}–{charEnd ?? "—"}
            </span>
          ) : null}
          {sourceId ? <span className="truncate">source: {sourceId}</span> : null}
        </figcaption>
      )}
    </figure>
  );
}
