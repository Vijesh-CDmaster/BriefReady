import {
  AlertTriangle,
  BadgeCheck,
  CheckCircle2,
  CircleAlert,
  CircleDashed,
  Compass,
  HelpCircle,
  Sparkles,
  XCircle,
  type LucideIcon,
} from "lucide-react";

import { cn } from "@/lib/utils";

export type RequirementStateKey =
  | "confirmed"
  | "unclear"
  | "missing"
  | "suggested"
  | "assumption"
  | "conflicting"
  | "approved"
  | "rejected"
  | "to_be_confirmed";

interface StateDefinition {
  key: RequirementStateKey;
  label: string;
  description: string;
  icon: LucideIcon;
  className: string;
}

export const REQUIREMENT_STATE_MAP: Record<RequirementStateKey, StateDefinition> = {
  confirmed: {
    key: "confirmed",
    label: "Confirmed",
    description: "Explicitly stated by the client and verified by an exact quote.",
    icon: CheckCircle2,
    className:
      "bg-[var(--state-confirmed-bg)] text-[var(--state-confirmed-fg)] border-[var(--state-confirmed-border)]",
  },
  unclear: {
    key: "unclear",
    label: "Unclear",
    description: "Mentioned in the source, but wording is vague or incomplete.",
    icon: HelpCircle,
    className:
      "bg-[var(--state-unclear-bg)] text-[var(--state-unclear-fg)] border-[var(--state-unclear-border)]",
  },
  missing: {
    key: "missing",
    label: "Missing",
    description: "Required project decision not supplied by the client.",
    icon: CircleAlert,
    className:
      "bg-[var(--state-missing-bg)] text-[var(--state-missing-fg)] border-[var(--state-missing-border)]",
  },
  suggested: {
    key: "suggested",
    label: "Suggested",
    description: "System recommendation; never treated as a client commitment.",
    icon: Sparkles,
    className:
      "bg-[var(--state-suggested-bg)] text-[var(--state-suggested-fg)] border-[var(--state-suggested-border)]",
  },
  assumption: {
    key: "assumption",
    label: "Assumption",
    description: "Human-added interpretation awaiting explicit confirmation.",
    icon: Compass,
    className:
      "bg-[var(--state-assumption-bg)] text-[var(--state-assumption-fg)] border-[var(--state-assumption-border)]",
  },
  conflicting: {
    key: "conflicting",
    label: "Conflicting",
    description: "Two or more source statements contradict one another.",
    icon: AlertTriangle,
    className:
      "bg-[var(--state-conflicting-bg)] text-[var(--state-conflicting-fg)] border-[var(--state-conflicting-border)]",
  },
  approved: {
    key: "approved",
    label: "Human-approved",
    description: "Reviewed and signed off by an authorized human.",
    icon: BadgeCheck,
    className:
      "bg-[var(--state-approved-bg)] text-[var(--state-approved-fg)] border-[var(--state-approved-border)]",
  },
  rejected: {
    key: "rejected",
    label: "Rejected",
    description: "Candidate suggestion or extraction dismissed during review.",
    icon: XCircle,
    className:
      "bg-[var(--state-rejected-bg)] text-[var(--state-rejected-fg)] border-[var(--state-rejected-border)] line-through",
  },
  to_be_confirmed: {
    key: "to_be_confirmed",
    label: "To be confirmed",
    description: "Open scope item pending client clarification.",
    icon: CircleDashed,
    className:
      "border-dashed bg-[var(--state-tbc-bg)] text-[var(--state-tbc-fg)] border-[var(--state-tbc-border)]",
  },
};

export const REQUIREMENT_STATES: StateDefinition[] = Object.values(
  REQUIREMENT_STATE_MAP,
);

export function StatusBadge({
  status,
  size = "sm",
  className,
}: {
  status: string;
  size?: "sm" | "md";
  className?: string;
}) {
  const def = REQUIREMENT_STATE_MAP[status as RequirementStateKey];
  const Icon = def?.icon ?? CircleDashed;
  const label = def?.label ?? status.replaceAll("_", " ");

  return (
    <span
      data-status={status}
      className={cn(
        "inline-flex w-fit shrink-0 items-center gap-1.5 rounded-full border font-medium whitespace-nowrap",
        size === "sm" ? "px-2 py-0.5 text-xs" : "px-2.5 py-1 text-xs",
        def?.className ??
          "bg-muted text-muted-foreground border-border",
        className,
      )}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
