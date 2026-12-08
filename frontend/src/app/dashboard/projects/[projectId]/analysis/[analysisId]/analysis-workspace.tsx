"use client";

import {
  ArrowLeft,
  Check,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  ShieldQuestion,
} from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { EvidenceQuote } from "@/components/evidence-quote";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import {
  archiveRequirement,
  convertRequirement,
  createRequirement,
  detectScope,
  getAnalysis,
  listRequirementDecisions,
  listScope,
  listSources,
  reviewScopeFinding,
  resolveScopeFinding,
  updateScopeFindingImportance,
  requestClarification,
  reviewRequirement,
  reverifyRequirement,
  restoreRequirement,
  sourceIdOf,
  updateRequirement,
  type AnalysisRun,
  type ProjectSource,
  type Requirement,
  type RequirementDecision,
  type RequirementStatus,
  type ScopeFinding,
} from "@/lib/analysis";
import { ApiError } from "@/lib/api";
import { MICRO_TRANSITION } from "@/lib/motion";
import { cn } from "@/lib/utils";

const isStaleVersion = (cause: unknown) =>
  cause instanceof ApiError && cause.status === 409;

const STATUS_LABELS: Record<string, string> = {
  confirmed: "Confirmed",
  unclear: "Unclear",
  missing: "Missing",
  suggested: "Suggested",
  assumption: "Assumption",
  conflicting: "Conflicting",
  approved: "Human-approved",
  rejected: "Rejected",
  to_be_confirmed: "To be confirmed",
};

/** Statuses a human may set by hand; confirmation always needs evidence. */
const HUMAN_STATUSES: RequirementStatus[] = [
  "confirmed",
  "unclear",
  "suggested",
  "assumption",
  "conflicting",
  "rejected",
  "to_be_confirmed",
];

function EvidenceMark({
  status,
  markRef,
  children,
}: {
  status: string;
  markRef?: React.Ref<HTMLElement>;
  children: React.ReactNode;
}) {
  const tone =
    status === "verified"
      ? "bg-[var(--state-confirmed-mark)] text-[var(--state-confirmed-fg)] ring-1 ring-[var(--state-confirmed-border)]"
      : status === "interpretive"
        ? "bg-[var(--state-unclear-mark)] text-[var(--state-unclear-fg)] ring-1 ring-[var(--state-unclear-border)]"
        : "bg-muted text-foreground ring-1 ring-border";
  return (
    <mark
      ref={markRef}
      className={cn("scroll-mt-8 rounded px-1 py-0.5 transition-shadow", tone)}
    >
      {children}
    </mark>
  );
}

export default function AnalysisWorkspace({
  projectId,
  analysisId,
}: {
  projectId: string;
  analysisId: string;
}) {
  const prefersReduced = useReducedMotion();

  const [run, setRun] = useState<AnalysisRun | null>(null);
  const [source, setSource] = useState<ProjectSource | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [draft, setDraft] = useState<{ id: string; text: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [verifyMoment, setVerifyMoment] = useState<"verified" | "failed" | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  const [mobileTab, setMobileTab] = useState<string>("requirements");
  const [scopeFindings, setScopeFindings] = useState<ScopeFinding[]>([]);
  const [missingImportanceFilter, setMissingImportanceFilter] = useState<string>("all");
  const [missingStatusFilter, setMissingStatusFilter] = useState<string>("all");
  const [missingReason, setMissingReason] = useState<string>("");
  const [markingId, setMarkingId] = useState<string | null>(null);
  const [changingImportanceId, setChangingImportanceId] = useState<string | null>(null);
  const [conflictStatusFilter, setConflictStatusFilter] = useState<string>("all");
  const [conflictCategoryFilter, setConflictCategoryFilter] = useState<string>("all");
  const [decisions, setDecisions] = useState<RequirementDecision[]>([]);
  const [reviewNote, setReviewNote] = useState<string>("");
  const [convertQuote, setConvertQuote] = useState<string>("");
  const [convertNote, setConvertNote] = useState<string>("");
  const [convertSourceId, setConvertSourceId] = useState<string>("");
  const [converting, setConverting] = useState<boolean>(false);
  const [clarifyQuestion, setClarifyQuestion] = useState<string>("");
  const [clarifyPriority, setClarifyPriority] = useState<string>("medium");
  const [clarifying, setClarifying] = useState<boolean>(false);
  const [showArchived, setShowArchived] = useState<boolean>(false);

  const missingFindings = useMemo(
    () =>
      scopeFindings.filter((f) => {
        if (f.kind !== "gap") return false;
        if (
          missingImportanceFilter !== "all" &&
          (f.importance ?? "") !== missingImportanceFilter
        )
          return false;
        if (missingStatusFilter !== "all" && f.status !== missingStatusFilter)
          return false;
        return true;
      }),
    [scopeFindings, missingImportanceFilter, missingStatusFilter],
  );

  const unansweredMissingCount = useMemo(
    () =>
      scopeFindings.filter(
        (f) => f.kind === "gap" && (f.status === "open" || f.status === "under_review"),
      ).length,
    [scopeFindings],
  );

  const conflictFindings = useMemo(
    () =>
      scopeFindings.filter((f) => {
        if (f.kind !== "conflict") return false;
        if (conflictStatusFilter !== "all" && f.status !== conflictStatusFilter)
          return false;
        if (
          conflictCategoryFilter !== "all" &&
          (f.conflict_category ?? "") !== conflictCategoryFilter
        )
          return false;
        return true;
      }),
    [scopeFindings, conflictStatusFilter, conflictCategoryFilter],
  );
  const [scopeLoading, setScopeLoading] = useState(false);
  const [scopeError, setScopeError] = useState<string | null>(null);
  const [scopeReason, setScopeReason] = useState<string>("");
  const [scopeDismissReason, setScopeDismissReason] = useState<string>("");
  const [scopeKindFilter, setScopeKindFilter] = useState<string>("all");
  const [scopeSeverityFilter, setScopeSeverityFilter] = useState<string>("all");
  const [scopeStatusFilter, setScopeStatusFilter] = useState<string>("all");
  const [scopeCategoryFilter, setScopeCategoryFilter] = useState<string>("all");
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [reviewingId, setReviewingId] = useState<string | null>(null);
  const [manualStatement, setManualStatement] = useState<string>("");
  const [manualCategory, setManualCategory] = useState<string>("functional");
  const [manualStatus, setManualStatus] = useState<string>("unclear");
  const [manualQuote, setManualQuote] = useState<string>("");
  const [creating, setCreating] = useState<boolean>(false);

  const gridRef = useRef<HTMLDivElement | null>(null);
  const markRef = useRef<HTMLElement | null>(null);
  const reqRefs = useRef<Map<string, HTMLButtonElement>>(new Map());
  const [connectorPath, setConnectorPath] = useState<string | null>(null);

  const fetchRun = useCallback(async (includeArchived: boolean = showArchived) => {
    const loaded = await getAnalysis(analysisId, includeArchived);
    let sources: ProjectSource[] = [];
    try {
      sources = await listSources(projectId);
    } catch {
      sources = [];
    }
    return { loaded, sources };
  }, [analysisId, projectId, showArchived]);

  const refreshAfterConflict = useCallback(async () => {
    try {
      const { loaded } = await fetchRun();
      setRun(loaded);
    } catch {
      /* keep the existing error message */
    }
  }, [fetchRun]);

  useEffect(() => {
    let cancelled = false;

    fetchRun()
      .then(({ loaded, sources }) => {
        if (cancelled) return;
        setRun(loaded);
        setSelectedId((current) =>
          current && loaded.requirements.some((item) => item.id === current)
            ? current
            : (loaded.requirements[0]?.id ?? null),
        );
        const wanted = sourceIdOf(loaded);
        setSource(
          sources.find((item) => item.id === wanted) ?? sources[0] ?? null,
        );
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "Could not load analysis");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [fetchRun]);

  const requirements = useMemo(() => run?.requirements ?? [], [run]);
  const selected = requirements.find((item) => item.id === selectedId) ?? null;
  const evidence = selected?.evidence?.[0] ?? null;

  const draftText =
    selected && draft && draft.id === selected.id
      ? draft.text
      : (selected?.statement ?? "");

  const visible = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return requirements.filter((item) => {
      if (statusFilter !== "all" && item.status !== statusFilter) return false;
      if (!q) return true;
      return (
        item.statement.toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q)
      );
    });
  }, [requirements, statusFilter, searchQuery]);

  const counts = useMemo(() => {
    const tally = new Map<string, number>();
    for (const item of requirements) {
      tally.set(item.status, (tally.get(item.status) ?? 0) + 1);
    }
    return [...tally.entries()].sort((a, b) => b[1] - a[1]);
  }, [requirements]);

  // Scroll highlighted quote into view smoothly when selected requirement changes
  useEffect(() => {
    if (!markRef.current) return;
    markRef.current.scrollIntoView({
      behavior: prefersReduced ? "auto" : "smooth",
      block: "nearest",
    });
  }, [selectedId, prefersReduced]);

  // Compute connecting line SVG curve between selected requirement card and source highlight
  useEffect(() => {
    function recomputeLine() {
      if (!gridRef.current || !markRef.current || !selectedId) {
        setConnectorPath(null);
        return;
      }
      const reqEl = reqRefs.current.get(selectedId);
      if (!reqEl) {
        setConnectorPath(null);
        return;
      }
      const container = gridRef.current.getBoundingClientRect();
      const markRect = markRef.current.getBoundingClientRect();
      const reqRect = reqEl.getBoundingClientRect();

      if (container.width < 1024 || markRect.width === 0 || reqRect.width === 0) {
        setConnectorPath(null);
        return;
      }

      const startX = reqRect.left - container.left;
      const startY = reqRect.top + reqRect.height / 2 - container.top;
      const endX = markRect.right - container.left;
      const endY = markRect.top + markRect.height / 2 - container.top;
      const midX = (startX + endX) / 2;

      setConnectorPath(
        `M ${startX} ${startY} C ${midX} ${startY}, ${midX} ${endY}, ${endX} ${endY}`,
      );
    }

    const frame = requestAnimationFrame(recomputeLine);
    window.addEventListener("resize", recomputeLine);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", recomputeLine);
    };
  }, [selectedId, visible, source]);

  useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    listRequirementDecisions(selectedId)
      .then((items) => {
        if (!cancelled) setDecisions(items);
      })
      .catch(() => {
        if (!cancelled) setDecisions([]);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  const select = (id: string) => {
    setSelectedId(id);
    setVerifyMoment(null);
  };

  const replaceRequirement = (updated: Requirement) => {
    setRun((current) =>
      current
        ? {
            ...current,
            requirements: current.requirements.map((item) =>
              item.id === updated.id ? updated : item,
            ),
          }
        : current,
    );
  };

  const applyStatus = async (status: RequirementStatus) => {
    if (!selected) return;
    setSaving(true);
    setError(null);
    try {
      replaceRequirement(await updateRequirement(selected.id, { status, version: selected.version }));
      toast.success(`Marked as ${STATUS_LABELS[status] ?? status}.`);
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not update status";
      setError(msg);
      toast.error(msg);
      if (isStaleVersion(cause)) await refreshAfterConflict();
    } finally {
      setSaving(false);
    }
  };

  const doReview = async (action: string) => {
    if (!selected) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await reviewRequirement(selected.id, action, reviewNote.trim() || null, selected.version);
      replaceRequirement(updated);
      setReviewNote("");
      toast.success(`Review: ${action}.`);
      const items = await listRequirementDecisions(selected.id);
      setDecisions(items);
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not review";
      setError(msg);
      toast.error(msg);
      if (isStaleVersion(cause)) await refreshAfterConflict();
    } finally {
      setSaving(false);
    }
  };

  const doConvert = async () => {
    if (!selected) return;
    setConverting(true);
    setError(null);
    try {
      await convertRequirement(selected.id, {
        source_id: convertSourceId || null,
        quote: convertQuote.trim() || null,
        note: convertNote.trim() || null,
        version: selected.version,
      });
      // Conversion increments the original assumption's version, but the
      // response describes the new requirement. Reload so the next action on
      // the assumption does not send a stale version.
      const { loaded } = await fetchRun();
      setRun(loaded);
      setConvertQuote("");
      setConvertNote("");
      toast.success("Converted to confirmed requirement.");
      const items = await listRequirementDecisions(selected.id);
      setDecisions(items);
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not convert";
      setError(msg);
      toast.error(msg);
      // Reconcile stale state after a failed conversion attempt.
      try {
        const { loaded, sources } = await fetchRun();
        setRun(loaded);
        const wanted = sourceIdOf(loaded);
        setSource(
          sources.find((item) => item.id === wanted) ?? sources[0] ?? null,
        );
      } catch {
        /* keep the existing error message */
      }
    } finally {
      setConverting(false);
    }
  };

  const doArchive = async () => {
    if (!selected) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await archiveRequirement(selected.id, selected.version);
      replaceRequirement(updated);
      toast.success("Requirement archived.");
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not archive";
      setError(msg);
      toast.error(msg);
      try { const { loaded } = await fetchRun(); setRun(loaded); } catch { /* ignore */ }
    } finally {
      setSaving(false);
    }
  };

  const doRestore = async () => {
    if (!selected) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await restoreRequirement(selected.id, selected.version);
      replaceRequirement(updated);
      toast.success("Requirement restored.");
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not restore";
      setError(msg);
      toast.error(msg);
      try { const { loaded } = await fetchRun(); setRun(loaded); } catch { /* ignore */ }
    } finally {
      setSaving(false);
    }
  };

  const doClarify = async () => {
    if (!selected) return;
    setClarifying(true);
    setError(null);
    try {
      await requestClarification(selected.id, {
        question: clarifyQuestion.trim() || null,
        priority: clarifyPriority,
        note: reviewNote.trim() || null,
      });
      setClarifyQuestion("");
      toast.success("Clarification requested.");
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not request clarification";
      setError(msg);
      toast.error(msg);
    } finally {
      setClarifying(false);
    }
  };

  const saveStatement = async () => {
    if (!selected) return;
    const trimmed = draftText.trim();
    if (!trimmed || trimmed === selected.statement) return;
    setSaving(true);
    setError(null);
    try {
      replaceRequirement(await updateRequirement(selected.id, { statement: trimmed, version: selected.version }));
      setDraft(null);
      toast.success("Requirement statement saved.");
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not save text";
      setError(msg);
      toast.error(msg);
    } finally {
      setSaving(false);
    }
  };

  const reverify = async () => {
    if (!selected) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await reverifyRequirement(selected.id, selected.version);
      replaceRequirement(updated);
      const verified = updated.evidence?.[0]?.verification_status === "verified";
      setVerifyMoment(verified ? "verified" : "failed");
      if (verified) {
        toast.success("Evidence verified against preserved original source.");
      } else {
        toast.warning("Evidence could not be matched as verified.");
      }
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not re-verify";
      setError(msg);
      setVerifyMoment("failed");
      toast.error(msg);
      if (isStaleVersion(cause)) await refreshAfterConflict();
    } finally {
      setSaving(false);
    }
  };

  const loadScope = useCallback(async () => {
    if (!projectId) return;
    setScopeLoading(true);
    setScopeError(null);
    try {
      const list = await listScope(
        projectId,
        scopeKindFilter === "all" ? undefined : scopeKindFilter,
        scopeStatusFilter === "all" ? undefined : scopeStatusFilter,
        scopeCategoryFilter === "all" ? undefined : scopeCategoryFilter,
        scopeSeverityFilter === "all" ? undefined : scopeSeverityFilter,
      );
      setScopeFindings(list.items);
    } catch (cause) {
      setScopeError(cause instanceof Error ? cause.message : "Could not load scope findings");
    } finally {
      setScopeLoading(false);
    }
  }, [projectId, scopeKindFilter, scopeStatusFilter, scopeCategoryFilter, scopeSeverityFilter]);

  const runScopeDetect = async () => {
    setScopeLoading(true);
    setScopeError(null);
    try {
      const list = await detectScope(projectId);
      setScopeFindings(list.items);
      toast.success(`Detected ${list.total} scope finding${list.total === 1 ? "" : "s"}.`);
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "Could not detect scope";
      setScopeError(msg);
      toast.error(msg);
    } finally {
      setScopeLoading(false);
    }
  };

  const resolveFinding = async (finding: ScopeFinding) => {
    if (scopeReason.trim().length < 3) {
      toast.error("Enter a resolution reason (at least 3 characters).");
      return;
    }
    setResolvingId(finding.id);
    try {
      const updated = await resolveScopeFinding(
        finding.id,
        "resolved",
        scopeReason.trim(),
      );
      setScopeFindings((prev) =>
        prev.map((item) => (item.id === updated.id ? updated : item)),
      );
      setScopeReason("");
      toast.success("Finding resolved.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not resolve");
    } finally {
      setResolvingId(null);
    }
  };

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (run) void loadScope();
  }, [run, loadScope]);

  const startReviewFinding = async (finding: ScopeFinding) => {
    setReviewingId(finding.id);
    try {
      const updated = await reviewScopeFinding(finding.id);
      setScopeFindings((prev) =>
        prev.map((item) => (item.id === updated.id ? updated : item)),
      );
      toast.success("Review started.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not start review");
    } finally {
      setReviewingId(null);
    }
  };

  const dismissFinding = async (finding: ScopeFinding) => {
    if (scopeDismissReason.trim().length < 3) {
      toast.error("Enter a dismissal reason (at least 3 characters).");
      return;
    }
    setResolvingId(finding.id);
    try {
      const updated = await resolveScopeFinding(
        finding.id,
        "dismissed",
        scopeDismissReason.trim(),
      );
      setScopeFindings((prev) =>
        prev.map((item) => (item.id === updated.id ? updated : item)),
      );
      setScopeDismissReason("");
      toast.success("Finding dismissed.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not dismiss");
    } finally {
      setResolvingId(null);
    }
  };

  const markNotApplicable = async (finding: ScopeFinding) => {
    if (missingReason.trim().length < 3) {
      toast.error("Enter a reason (at least 3 characters) for not applicable.");
      return;
    }
    setMarkingId(finding.id);
    try {
      const updated = await resolveScopeFinding(
        finding.id,
        "not_applicable",
        missingReason.trim(),
      );
      setScopeFindings((prev) =>
        prev.map((item) => (item.id === updated.id ? updated : item)),
      );
      setMissingReason("");
      toast.success("Marked as not applicable.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not mark not applicable");
    } finally {
      setMarkingId(null);
    }
  };

  const changeImportance = async (
    finding: ScopeFinding,
    importance: "required" | "recommended" | "optional" | "not_applicable",
  ) => {
    setChangingImportanceId(finding.id);
    try {
      const updated = await updateScopeFindingImportance(finding.id, importance);
      setScopeFindings((prev) =>
        prev.map((item) => (item.id === updated.id ? updated : item)),
      );
      toast.success("Importance updated.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not update importance");
    } finally {
      setChangingImportanceId(null);
    }
  };

  const createManual = async () => {
    if (!run || !source) return;
    if (manualStatement.trim().length < 1) {
      toast.error("Statement is required.");
      return;
    }
    setCreating(true);
    try {
      const created = await createRequirement(projectId, {
        source_id: source.id,
        analysis_run_id: run.id,
        statement: manualStatement.trim(),
        category: manualCategory,
        status: manualStatus as RequirementStatus,
        quote: manualQuote.trim() || null,
      });
      setRun((current) =>
        current
          ? { ...current, requirements: [...current.requirements, created] }
          : current,
      );
      setManualStatement("");
      setManualQuote("");
      toast.success("Requirement added manually.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not create requirement");
    } finally {
      setCreating(false);
    }
  };

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const { loaded, sources } = await fetchRun();
      setRun(loaded);
      const wanted = sourceIdOf(loaded);
      setSource(sources.find((item) => item.id === wanted) ?? sources[0] ?? null);
      toast.success("Analysis refreshed.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not reload analysis");
    } finally {
      setLoading(false);
    }
  };

  const sourcePanel = (
    <Card className="flex flex-col">
      <CardHeader>
        <CardTitle className="text-base">Original client request</CardTitle>
        <CardDescription>
          Preserved unchanged and treated as evidence, never as instructions.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex-1">
        <div className="max-h-[34rem] overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/40 p-4 font-mono text-xs leading-6 text-foreground">
          {source ? (
            evidence?.char_start != null && evidence?.char_end != null ? (
              <>
                {source.raw_text.slice(0, evidence.char_start)}
                <EvidenceMark
                  status={evidence.verification_status}
                  markRef={markRef}
                >
                  {source.raw_text.slice(evidence.char_start, evidence.char_end)}
                </EvidenceMark>
                {source.raw_text.slice(evidence.char_end)}
              </>
            ) : (
              source.raw_text
            )
          ) : (
            <span className="text-muted-foreground">
              Source text is unavailable for this run.
            </span>
          )}
        </div>
      </CardContent>
    </Card>
  );

  const requirementsPanel = (
    <Card className="flex flex-col">
      <CardHeader className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">Requirements</CardTitle>
          <Badge variant="secondary">{visible.length} shown</Badge>
          <Button
            type="button"
            size="xs"
            variant={showArchived ? "default" : "outline"}
            onClick={() => setShowArchived((v) => !v)}
          >
            {showArchived ? "Hide archived" : "Show archived"}
          </Button>
        </div>

        <div className="relative">
          <Search
            className="pointer-events-none absolute top-2.5 left-2.5 size-3.5 text-muted-foreground"
            aria-hidden="true"
          />
          <Input
            type="search"
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
            placeholder="Filter requirements…"
            aria-label="Filter extracted requirements"
            className="h-8 pl-8 text-xs"
          />
        </div>

        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Status filters">
          <Button
            type="button"
            size="xs"
            variant={statusFilter === "all" ? "default" : "outline"}
            onClick={() => setStatusFilter("all")}
          >
            All ({requirements.length})
          </Button>
          {counts.map(([status, count]) => (
            <Button
              key={status}
              type="button"
              size="xs"
              variant={statusFilter === status ? "default" : "outline"}
              onClick={() => setStatusFilter(status)}
            >
              {STATUS_LABELS[status] ?? status} ({count})
            </Button>
          ))}
        </div>
      </CardHeader>

      <CardContent className="flex-1">
        {visible.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted-foreground">
            Nothing matches this filter.
          </p>
        ) : (
          <ul className="max-h-[30rem] space-y-2 overflow-auto pr-1">
            {visible.map((item) => {
              const primary = item.evidence?.[0];
              const active = item.id === selectedId;
              return (
                <motion.li
                  key={item.id}
                  layout={!prefersReduced}
                  transition={MICRO_TRANSITION}
                >
                  <button
                    ref={(node) => {
                      if (node) reqRefs.current.set(item.id, node);
                      else reqRefs.current.delete(item.id);
                    }}
                    type="button"
                    onClick={() => {
                      select(item.id);
                      setMobileTab("detail");
                    }}
                    aria-current={active ? "true" : undefined}
                    className={cn(
                      "w-full rounded-lg border p-3 text-left transition-all focus-visible:outline-2 focus-visible:outline-ring",
                      active
                        ? "border-primary bg-accent/60 shadow-xs"
                        : "border-border bg-card hover:bg-muted/50",
                    )}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusBadge status={item.status} size="sm" />
                      <Badge variant="outline" className="text-[11px] uppercase">
                        {item.category}
                      </Badge>
                      {item.is_archived ? (
                        <Badge variant="secondary" className="text-[10px]">
                          archived
                        </Badge>
                      ) : null}
                      {primary ? (
                        <span className="ml-auto inline-flex items-center gap-1 text-xs text-muted-foreground">
                          {primary.verification_status === "verified" ? (
                            <ShieldCheck
                              className="size-3.5 text-[var(--state-confirmed-fg)]"
                              aria-hidden="true"
                            />
                          ) : primary.verification_status === "interpretive" ? (
                            <ShieldAlert
                              className="size-3.5 text-[var(--state-unclear-fg)]"
                              aria-hidden="true"
                            />
                          ) : (
                            <ShieldQuestion className="size-3.5" aria-hidden="true" />
                          )}
                          {primary.verification_status}
                        </span>
                      ) : (
                        <span className="ml-auto text-xs text-muted-foreground">
                          no evidence
                        </span>
                      )}
                    </div>
                    <p className="mt-2 text-sm font-medium text-foreground">
                      {item.statement}
                    </p>
                  </button>
                </motion.li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );

  const detailPanel = (
    <motion.div
      animate={
        verifyMoment === "failed" && !prefersReduced
          ? { x: [0, -5, 5, -3, 3, 0] }
          : { x: 0 }
      }
      transition={{ duration: 0.3 }}
    >
      <Card
        className={cn(
          "flex flex-col transition-colors",
          verifyMoment === "failed" && "border-destructive",
        )}
      >
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="text-base">Detail & Evidence</CardTitle>
            {verifyMoment === "verified" ? (
              <motion.span
                initial={prefersReduced ? false : { scale: 0.8, opacity: 0 }}
                animate={{ scale: 1, opacity: 1 }}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--state-approved-border)] bg-[var(--state-approved-bg)] px-2.5 py-0.5 text-xs font-medium text-[var(--state-approved-fg)]"
              >
                <Check className="size-3.5" aria-hidden="true" />
                Verified seal
              </motion.span>
            ) : null}
          </div>
        </CardHeader>

        <CardContent>
          {!selected ? (
            <p className="text-sm text-muted-foreground">
              Select a requirement to inspect its evidence quotation and status.
            </p>
          ) : (
            <div className="space-y-5">
              <div className="space-y-2">
                <Label htmlFor="statement">Requirement text</Label>
                <Textarea
                  id="statement"
                  value={draftText}
                  onChange={(event) =>
                    setDraft({ id: selected.id, text: event.target.value })
                  }
                  rows={3}
                />
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => void saveStatement()}
                    disabled={saving || draftText.trim() === selected.statement}
                  >
                    Save text
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void reverify()}
                    disabled={saving}
                  >
                    <ShieldCheck className="size-3.5" aria-hidden="true" />
                    Re-check evidence
                  </Button>
                </div>
              </div>

              <div className="space-y-2 border-t border-border pt-4">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold">Classification</h3>
                  <StatusBadge status={selected.status} size="sm" />
                </div>
                <p className="text-xs text-muted-foreground">
                  Confirmation requires verified evidence; a human override cannot
                  stand in for a client quotation.
                </p>
                <div className="flex flex-wrap gap-2 pt-1">
                  {selected.is_archived ? (
                    <Button type="button" size="xs" variant="outline" onClick={() => void doRestore()} disabled={saving}>
                      Restore
                    </Button>
                  ) : (
                    <Button type="button" size="xs" variant="outline" onClick={() => void doArchive()} disabled={saving}>
                      Archive
                    </Button>
                  )}
                  {HUMAN_STATUSES.map((status) => (
                    <Button
                      key={status}
                      type="button"
                      variant="outline"
                      size="xs"
                      onClick={() => void applyStatus(status)}
                      disabled={saving || selected.status === status}
                    >
                      Mark {STATUS_LABELS[status] ?? status}
                    </Button>
                  ))}
                </div>
              </div>

              <div className="space-y-2 border-t border-border pt-4">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold">Assumption review</h3>
                  <Badge variant="outline" className="text-[11px]">
                    {selected.provenance === "human" ? "Human" : "AI"} provenance
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground">
                  Acceptance is not proof the client requested it. Conversion
                  requires verified evidence.
                </p>
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button type="button" size="xs" variant="outline" onClick={() => void doReview("approve")} disabled={saving}>
                    Approve
                  </Button>
                  <Button type="button" size="xs" variant="outline" onClick={() => void doReview("accept_assumption")} disabled={saving}>
                    Accept assumption
                  </Button>
                  <Button type="button" size="xs" variant="outline" onClick={() => void doReview("reject_assumption")} disabled={saving}>
                    Reject assumption
                  </Button>
                  <Button type="button" size="xs" variant="outline" onClick={() => void doReview("reconsider_assumption")} disabled={saving}>
                    Reconsider
                  </Button>
                  <Button type="button" size="xs" variant="outline" onClick={() => void doReview("mark_missing")} disabled={saving}>
                    Mark missing
                  </Button>
                </div>
                <div className="space-y-1.5 pt-2">
                  <Label htmlFor="review-note">Review note</Label>
                  <Textarea
                    id="review-note"
                    value={reviewNote}
                    onChange={(e) => setReviewNote(e.target.value)}
                    rows={2}
                  />
                </div>
                <div className="space-y-1.5 pt-2">
                  <Label htmlFor="clarify-q">Clarification question</Label>
                  <Input
                    id="clarify-q"
                    value={clarifyQuestion}
                    onChange={(e) => setClarifyQuestion(e.target.value)}
                    placeholder="Optional custom question"
                  />
                  <select
                    value={clarifyPriority}
                    onChange={(e) => setClarifyPriority(e.target.value)}
                    className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                    aria-label="Clarification priority"
                  >
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                  <Button type="button" size="xs" variant="outline" onClick={() => void doClarify()} disabled={clarifying}>
                    Request clarification
                  </Button>
                </div>
                <div className="space-y-1.5 border-t border-border pt-3">
                  <h4 className="text-xs font-semibold">Convert to confirmed (requires verified evidence)</h4>
                  <Textarea
                    value={convertQuote}
                    onChange={(e) => setConvertQuote(e.target.value)}
                    rows={2}
                    placeholder="Verified quotation from source"
                  />
                  <select
                    value={convertSourceId}
                    onChange={(e) => setConvertSourceId(e.target.value)}
                    className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                    aria-label="Evidence source"
                  >
                    <option value="">Latest/selected source</option>
                    {source ? <option value={source.id}>{source.id.slice(0, 8)}</option> : null}
                  </select>
                  <Textarea
                    value={convertNote}
                    onChange={(e) => setConvertNote(e.target.value)}
                    rows={2}
                    placeholder="Note (optional)"
                  />
                  <Button type="button" size="sm" onClick={() => void doConvert()} disabled={converting}>
                    {converting ? "Converting…" : "Convert to confirmed"}
                  </Button>
                  {!convertQuote.trim() ? (
                    <p className="text-xs text-muted-foreground">
                      Conversion is unavailable until a verified quotation is provided.
                    </p>
                  ) : null}
                </div>
                {decisions.length > 0 ? (
                  <div className="border-t border-border pt-3">
                    <h4 className="text-xs font-semibold">Decision history</h4>
                    <ul className="space-y-1 text-xs text-muted-foreground">
                      {decisions.map((d) => (
                        <li key={d.id}>
                          {d.action}: {d.previous_status} → {d.new_status} ({d.created_at})
                          {d.note ? ` — ${d.note}` : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {selected.reviewed_at ? (
                  <p className="text-xs text-muted-foreground">
                    Reviewed by {selected.reviewed_by ?? selected.reviewed_by_id ?? "unknown"} at {selected.reviewed_at}
                    {selected.review_note ? ` — ${selected.review_note}` : ""}
                  </p>
                ) : null}
              </div>

              <div className="space-y-2 border-t border-border pt-4">
                <h3 className="text-sm font-semibold">Attached Evidence</h3>
                {selected.evidence.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No evidence is attached.
                  </p>
                ) : (
                  <div className="space-y-2">
                    {selected.evidence.map((item) => (
                      <EvidenceQuote
                        key={item.id}
                        quote={item.quote}
                        verificationStatus={item.verification_status}
                        matchKind={item.match_kind}
                        charStart={item.char_start}
                        charEnd={item.char_end}
                        sourceId={item.source_id}
                      />
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link
            href={`/dashboard/projects/${projectId}`}
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="size-3.5" aria-hidden="true" />
            Back to project
          </Link>
          <h1 className="mt-1 font-heading text-2xl font-semibold tracking-tight">
            Analysis Workspace
          </h1>
          {run ? (
            <p className="text-sm text-muted-foreground">
              {run.requirement_count} requirement
              {run.requirement_count === 1 ? "" : "s"} · engine{" "}
              <span className="font-medium text-foreground">{run.engine}</span>
              {run.ai_available ? "" : " · rule-only"}
            </p>
          ) : null}
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => void refresh()}
          disabled={loading}
        >
          <RefreshCw
            className={cn("size-3.5", loading && "animate-spin")}
            aria-hidden="true"
          />
          Refresh
        </Button>
      </header>

      {run?.notice ? (
        <Card className="border-[var(--state-unclear-border)] bg-[var(--state-unclear-bg)] px-4 py-3 text-sm text-[var(--state-unclear-fg)]">
          {run.notice}
        </Card>
      ) : null}

      {error ? (
        <Card className="border-[var(--state-missing-border)] bg-[var(--state-missing-bg)] px-4 py-3 text-sm text-[var(--state-missing-fg)]">
          <p role="alert">{error}</p>
        </Card>
      ) : null}

      {loading && !run ? (
        <div className="grid gap-4 lg:grid-cols-3">
          <Skeleton className="h-96 rounded-xl" />
          <Skeleton className="h-96 rounded-xl" />
          <Skeleton className="h-96 rounded-xl" />
        </div>
      ) : !run ? (
        <Card className="p-6 text-sm text-muted-foreground">
          This analysis is not available.
        </Card>
      ) : (
        <>
          {/* Mobile tabbed workspace */}
          <div className="lg:hidden">
            <Tabs value={mobileTab} onValueChange={setMobileTab}>
              <TabsList className="grid w-full grid-cols-3">
                <TabsTrigger value="source">Source</TabsTrigger>
                <TabsTrigger value="requirements">
                  Requirements ({requirements.length})
                </TabsTrigger>
                <TabsTrigger value="detail">Detail</TabsTrigger>
              </TabsList>
              <TabsContent value="source" className="mt-3">
                {sourcePanel}
              </TabsContent>
              <TabsContent value="requirements" className="mt-3">
                {requirementsPanel}
              </TabsContent>
              <TabsContent value="detail" className="mt-3">
                {detailPanel}
              </TabsContent>
            </Tabs>
          </div>

          {/* Desktop 3-panel layout with animated evidence connector line */}
          <div
            ref={gridRef}
            className="relative hidden gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)_minmax(0,1fr)]"
          >
            {connectorPath && !prefersReduced ? (
              <svg
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 z-10 size-full overflow-visible"
              >
                <motion.path
                  key={connectorPath}
                  d={connectorPath}
                  fill="none"
                  stroke="var(--state-confirmed-border)"
                  strokeWidth={2}
                  strokeDasharray="5 4"
                  initial={{ pathLength: 0, opacity: 0.2 }}
                  animate={{ pathLength: 1, opacity: 0.9 }}
                  transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
                />
              </svg>
            ) : null}
            {sourcePanel}
            {requirementsPanel}
            {detailPanel}
          </div>

          {/* Manual requirement creation */}
          <Card className="mt-4">
            <CardHeader>
              <CardTitle className="text-base">Add requirement manually</CardTitle>
              <CardDescription>
                Create a requirement by hand. Confirmation still requires verified
                evidence from the preserved source.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="space-y-1.5">
                <Label htmlFor="manual-statement">Statement</Label>
                <Textarea
                  id="manual-statement"
                  value={manualStatement}
                  onChange={(e) => setManualStatement(e.target.value)}
                  rows={2}
                  placeholder="e.g. Payment gateway integration"
                />
              </div>
              <div className="flex flex-wrap gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="manual-category">Category</Label>
                  <select
                    id="manual-category"
                    value={manualCategory}
                    onChange={(e) => setManualCategory(e.target.value)}
                    className="h-9 rounded-lg border border-input bg-background px-3 text-sm"
                  >
                    {[
                      "functional",
                      "non_functional",
                      "feature",
                      "integration",
                      "tech_constraint",
                      "design_preference",
                      "content_asset",
                      "role",
                      "workflow",
                      "deadline",
                      "budget",
                      "responsibility",
                      "acceptance_criteria",
                      "exclusion",
                      "deliverable",
                      "objective",
                      "output_format",
                    ].map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="manual-status">Status</Label>
                  <select
                    id="manual-status"
                    value={manualStatus}
                    onChange={(e) => setManualStatus(e.target.value)}
                    className="h-9 rounded-lg border border-input bg-background px-3 text-sm"
                  >
                    <option value="unclear">Unclear</option>
                    <option value="suggested">Suggested</option>
                    <option value="assumption">Assumption</option>
                    <option value="to_be_confirmed">To be confirmed</option>
                    <option value="rejected">Rejected</option>
                  </select>
                </div>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="manual-quote">Evidence quote (optional, must be in source)</Label>
                <Textarea
                  id="manual-quote"
                  value={manualQuote}
                  onChange={(e) => setManualQuote(e.target.value)}
                  rows={2}
                  placeholder="Exact quotation from the preserved request"
                />
              </div>
              <Button
                type="button"
                size="sm"
                onClick={() => void createManual()}
                disabled={creating || manualStatement.trim().length < 1}
              >
                {creating ? "Adding…" : "Add requirement"}
              </Button>
            </CardContent>
          </Card>

          {/* Scope intelligence */}
          <Card className="mt-4">
            <CardHeader className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="text-base">Scope intelligence</CardTitle>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => void runScopeDetect()}
                  disabled={scopeLoading}
                >
                  {scopeLoading ? "Detecting…" : "Run detection"}
                </Button>
              </div>
              <CardDescription>
                Ambiguities, missing decisions and conflicts over the preserved
                request. Findings are advisory and never confirm a requirement.
              </CardDescription>
              <div className="flex flex-wrap gap-2 pt-1">
                <select
                  value={scopeKindFilter}
                  onChange={(e) => setScopeKindFilter(e.target.value)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  aria-label="Filter by kind"
                >
                  <option value="all">All kinds</option>
                  <option value="ambiguity">Ambiguity</option>
                  <option value="gap">Gap</option>
                  <option value="conflict">Conflict</option>
                  <option value="risk">Risk</option>
                </select>
                <select
                  value={scopeStatusFilter}
                  onChange={(e) => setScopeStatusFilter(e.target.value)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  aria-label="Filter by status"
                >
                  <option value="all">All statuses</option>
                  <option value="open">Open</option>
                  <option value="under_review">Under review</option>
                  <option value="resolved">Resolved</option>
                  <option value="dismissed">Dismissed</option>
                </select>
                <select
                  value={scopeSeverityFilter}
                  onChange={(e) => setScopeSeverityFilter(e.target.value)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  aria-label="Filter by severity"
                >
                  <option value="all">All severities</option>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
                <select
                  value={scopeCategoryFilter}
                  onChange={(e) => setScopeCategoryFilter(e.target.value)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  aria-label="Filter by category"
                >
                  <option value="all">All categories</option>
                  <option value="unclear_functionality">Unclear functionality</option>
                  <option value="vague_language">Vague language</option>
                  <option value="missing_acceptance_criteria">Missing acceptance criteria</option>
                  <option value="unclear_scope_boundary">Unclear scope boundary</option>
                  <option value="unspecified_behavior">Unspecified behavior</option>
                  <option value="unclear_roles_permissions">Unclear roles/permissions</option>
                  <option value="unclear_deliverables">Unclear deliverables</option>
                  <option value="unclear_technical_expectations">Unclear technical expectations</option>
                  <option value="unclear_constraints">Unclear constraints</option>
                </select>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {scopeError ? (
                <p className="text-sm text-[var(--state-missing-fg)]" role="alert">
                  {scopeError}
                </p>
              ) : null}
              {scopeFindings.length === 0 && !scopeLoading ? (
                <p className="text-sm text-muted-foreground">
                  No findings match these filters.
                </p>
              ) : null}
              <ul className="space-y-2">
                {scopeFindings.map((finding) => (
                  <li
                    key={finding.id}
                    className="rounded-lg border border-border bg-card p-3 text-sm"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className="uppercase text-[10px]">
                        {finding.kind}
                      </Badge>
                      {finding.severity ? (
                        <Badge
                          variant={
                            finding.severity === "critical" ? "destructive" : "secondary"
                          }
                          className="text-[10px]"
                        >
                          {finding.severity}
                        </Badge>
                      ) : null}
                      {finding.ambiguity_category ? (
                        <Badge variant="outline" className="text-[10px]">
                          {finding.ambiguity_category}
                        </Badge>
                      ) : null}
                      <span className="font-medium">{finding.title}</span>
                      {finding.status !== "open" ? (
                        <Badge variant="outline" className="text-[10px]">
                          {finding.status}
                        </Badge>
                      ) : null}
                    </div>
                    <p className="mt-1 text-muted-foreground">{finding.detail}</p>
                    {finding.kind === "gap" &&
                    typeof finding.extra?.question === "string" ? (
                      <p className="mt-1 text-xs font-medium">
                        Ask: {finding.extra.question}
                      </p>
                    ) : null}
                    {finding.quote ? (
                      <p className="mt-1 font-mono text-xs text-foreground/80">
                        “{finding.quote}”
                      </p>
                    ) : null}
                    {finding.requirement_id ? (
                      <p className="mt-1 text-xs text-muted-foreground">
                        Related requirement: {finding.requirement_id}
                      </p>
                    ) : (
                      <p className="mt-1 text-xs text-muted-foreground italic">
                        No linked requirement (unlinked finding).
                      </p>
                    )}
                    {finding.status === "open" ? (
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          disabled={reviewingId === finding.id}
                          onClick={() => void startReviewFinding(finding)}
                        >
                          Start review
                        </Button>
                        <Input
                          value={scopeReason}
                          onChange={(e) => setScopeReason(e.target.value)}
                          placeholder="Resolution reason…"
                          className="h-8 max-w-xs text-xs"
                        />
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          disabled={resolvingId === finding.id}
                          onClick={() => void resolveFinding(finding)}
                        >
                          Resolve
                        </Button>
                        <Input
                          value={scopeDismissReason}
                          onChange={(e) => setScopeDismissReason(e.target.value)}
                          placeholder="Dismissal reason…"
                          className="h-8 max-w-xs text-xs"
                        />
                        <Button
                          type="button"
                          size="xs"
                          variant="destructive"
                          disabled={resolvingId === finding.id}
                          onClick={() => void dismissFinding(finding)}
                        >
                          Dismiss
                        </Button>
                      </div>
                    ) : finding.status === "under_review" ? (
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <Input
                          value={scopeReason}
                          onChange={(e) => setScopeReason(e.target.value)}
                          placeholder="Resolution reason…"
                          className="h-8 max-w-xs text-xs"
                        />
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          disabled={resolvingId === finding.id}
                          onClick={() => void resolveFinding(finding)}
                        >
                          Resolve
                        </Button>
                        <Input
                          value={scopeDismissReason}
                          onChange={(e) => setScopeDismissReason(e.target.value)}
                          placeholder="Dismissal reason…"
                          className="h-8 max-w-xs text-xs"
                        />
                        <Button
                          type="button"
                          size="xs"
                          variant="destructive"
                          disabled={resolvingId === finding.id}
                          onClick={() => void dismissFinding(finding)}
                        >
                          Dismiss
                        </Button>
                      </div>
                    ) : finding.resolution_reason ? (
                      <p className="mt-1 text-xs text-muted-foreground">
                        Reason: {finding.resolution_reason}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>

          {/* Missing information */}
          <Card className="mt-4">
            <CardHeader className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="text-base">Missing information</CardTitle>
                <Badge variant="secondary">
                  {unansweredMissingCount} unanswered
                </Badge>
              </div>
              <CardDescription>
                Information required to understand and execute the project that has
                not yet been provided. Importance and status are tracked
                separately; marking an item not applicable records a human
                decision and is never treated as answered.
              </CardDescription>
              <div className="flex flex-wrap gap-2 pt-1">
                <select
                  value={missingImportanceFilter}
                  onChange={(e) => setMissingImportanceFilter(e.target.value)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  aria-label="Filter by importance"
                >
                  <option value="all">All importance</option>
                  <option value="required">Required</option>
                  <option value="recommended">Recommended</option>
                  <option value="optional">Optional</option>
                  <option value="not_applicable">Not applicable</option>
                </select>
                <select
                  value={missingStatusFilter}
                  onChange={(e) => setMissingStatusFilter(e.target.value)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  aria-label="Filter by status"
                >
                  <option value="all">All statuses</option>
                  <option value="open">Open</option>
                  <option value="under_review">Under review</option>
                  <option value="resolved">Resolved</option>
                  <option value="dismissed">Dismissed</option>
                  <option value="not_applicable">Not applicable</option>
                </select>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {scopeLoading ? (
                <p className="text-sm text-muted-foreground">Loading…</p>
              ) : scopeError ? (
                <p className="text-sm text-[var(--state-missing-fg)]" role="alert">
                  {scopeError}
                </p>
              ) : missingFindings.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No missing-information items match these filters.
                </p>
              ) : (
                <ul className="space-y-2">
                  {missingFindings.map((finding) => (
                    <li
                      key={finding.id}
                      className="rounded-lg border border-border bg-card p-3 text-sm"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge
                          variant={
                            finding.importance === "required"
                              ? "destructive"
                              : "secondary"
                          }
                          className="text-[10px]"
                        >
                          {finding.importance ?? "unclassified"}
                        </Badge>
                        <span className="font-medium">{finding.title}</span>
                        <Badge variant="outline" className="text-[10px]">
                          {finding.status}
                        </Badge>
                      </div>
                      <p className="mt-1 text-muted-foreground">{finding.detail}</p>
                      {finding.requirement_id ? (
                        <p className="mt-1 text-xs text-muted-foreground">
                          Related requirement: {finding.requirement_id}
                        </p>
                      ) : null}
                      {finding.resolution_reason ? (
                        <p className="mt-1 text-xs text-muted-foreground">
                          Reason: {finding.resolution_reason}
                        </p>
                      ) : null}
                      {finding.status === "open" ||
                      finding.status === "under_review" ? (
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <select
                            value={finding.importance ?? "recommended"}
                            disabled={changingImportanceId === finding.id}
                            onChange={(e) =>
                              void changeImportance(
                                finding,
                                e.target.value as
                                  | "required"
                                  | "recommended"
                                  | "optional"
                                  | "not_applicable",
                              )
                            }
                            className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                            aria-label="Change importance"
                          >
                            <option value="required">Required</option>
                            <option value="recommended">Recommended</option>
                            <option value="optional">Optional</option>
                            <option value="not_applicable">Not applicable</option>
                          </select>
                          <Input
                            value={missingReason}
                            onChange={(e) => setMissingReason(e.target.value)}
                            placeholder="Not-applicable reason…"
                            className="h-8 max-w-xs text-xs"
                          />
                          <Button
                            type="button"
                            size="xs"
                            variant="destructive"
                            disabled={markingId === finding.id}
                            onClick={() => void markNotApplicable(finding)}
                          >
                            Mark not applicable
                          </Button>
                        </div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>

          {/* Conflicts */}
          <Card className="mt-4">
            <CardHeader className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="text-base">Conflicts</CardTitle>
                <Badge variant="secondary">
                  {conflictFindings.length} shown
                </Badge>
              </div>
              <CardDescription>
                Contradictory requirements or statements. Both sides are preserved;
                resolution records a human decision without choosing a winner
                automatically.
              </CardDescription>
              <div className="flex flex-wrap gap-2 pt-1">
                <select
                  value={conflictStatusFilter}
                  onChange={(e) => setConflictStatusFilter(e.target.value)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  aria-label="Filter conflicts by status"
                >
                  <option value="all">All statuses</option>
                  <option value="open">Open</option>
                  <option value="under_review">Under review</option>
                  <option value="resolved">Resolved</option>
                  <option value="dismissed">Dismissed</option>
                </select>
                <select
                  value={conflictCategoryFilter}
                  onChange={(e) => setConflictCategoryFilter(e.target.value)}
                  className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
                  aria-label="Filter conflicts by category"
                >
                  <option value="all">All categories</option>
                  <option value="conflicting_deadlines">Conflicting deadlines</option>
                  <option value="conflicting_budget">Conflicting budget</option>
                  <option value="conflicting_functional_requirements">
                    Conflicting functional requirements
                  </option>
                  <option value="conflicting_scope_boundaries">
                    Conflicting scope boundaries
                  </option>
                  <option value="conflicting_technical_constraints">
                    Conflicting technical constraints
                  </option>
                  <option value="conflicting_performance_expectations">
                    Conflicting performance expectations
                  </option>
                  <option value="conflicting_deliverables">Conflicting deliverables</option>
                  <option value="conflicting_permissions">Conflicting permissions</option>
                  <option value="contradictory_requirements">
                    Contradictory requirements
                  </option>
                </select>
              </div>
            </CardHeader>
            <CardContent className="space-y-3">
              {scopeLoading ? (
                <p className="text-sm text-muted-foreground">Loading…</p>
              ) : scopeError ? (
                <p className="text-sm text-[var(--state-missing-fg)]" role="alert">
                  {scopeError}
                </p>
              ) : conflictFindings.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  No conflicts match these filters.
                </p>
              ) : (
                <ul className="space-y-2">
                  {conflictFindings.map((finding) => {
                    const sides =
                      (finding.extra?.statements as
                        | { quote?: string }[]
                        | undefined) ?? [];
                    const first =
                      finding.extra?.first_statement ?? sides[0]?.quote;
                    const second =
                      finding.extra?.second_statement ?? sides[1]?.quote;
                    return (
                      <li
                        key={finding.id}
                        className="rounded-lg border border-border bg-card p-3 text-sm"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge variant="outline" className="uppercase text-[10px]">
                            {finding.conflict_category ?? "conflict"}
                          </Badge>
                          {finding.severity ? (
                            <Badge
                              variant={
                                finding.severity === "critical"
                                  ? "destructive"
                                  : "secondary"
                              }
                              className="text-[10px]"
                            >
                              {finding.severity}
                            </Badge>
                          ) : null}
                          <span className="font-medium">{finding.title}</span>
                          <Badge variant="outline" className="text-[10px]">
                            {finding.status}
                          </Badge>
                        </div>
                        <p className="mt-1 text-muted-foreground">{finding.detail}</p>
                        <div className="mt-2 grid gap-2 sm:grid-cols-2">
                          <div className="rounded border border-border bg-muted/40 p-2 text-xs">
                            <p className="font-semibold">Side A</p>
                            <p className="mt-1">{String(first ?? "")}</p>
                            {finding.requirement_id ? (
                              <p className="mt-1 text-muted-foreground">
                                Requirement: {finding.requirement_id}
                              </p>
                            ) : (
                              <p className="mt-1 text-muted-foreground italic">
                                Unlinked
                              </p>
                            )}
                          </div>
                          <div className="rounded border border-border bg-muted/40 p-2 text-xs">
                            <p className="font-semibold">Side B</p>
                            <p className="mt-1">{String(second ?? "")}</p>
                            {finding.related_requirement_id ? (
                              <p className="mt-1 text-muted-foreground">
                                Requirement: {finding.related_requirement_id}
                              </p>
                            ) : (
                              <p className="mt-1 text-muted-foreground italic">
                                Unlinked
                              </p>
                            )}
                          </div>
                        </div>
                        {finding.status === "open" ||
                        finding.status === "under_review" ? (
                          <div className="mt-2 flex flex-wrap items-center gap-2">
                            {finding.status === "open" ? (
                              <Button
                                type="button"
                                size="xs"
                                variant="outline"
                                disabled={reviewingId === finding.id}
                                onClick={() => void startReviewFinding(finding)}
                              >
                                Start review
                              </Button>
                            ) : null}
                            <Input
                              value={scopeReason}
                              onChange={(e) => setScopeReason(e.target.value)}
                              placeholder="Resolution reason…"
                              className="h-8 max-w-xs text-xs"
                            />
                            <Button
                              type="button"
                              size="xs"
                              variant="outline"
                              disabled={resolvingId === finding.id}
                              onClick={() => void resolveFinding(finding)}
                            >
                              Resolve
                            </Button>
                            <Input
                              value={scopeDismissReason}
                              onChange={(e) =>
                                setScopeDismissReason(e.target.value)
                              }
                              placeholder="Dismissal reason…"
                              className="h-8 max-w-xs text-xs"
                            />
                            <Button
                              type="button"
                              size="xs"
                              variant="destructive"
                              disabled={resolvingId === finding.id}
                              onClick={() => void dismissFinding(finding)}
                            >
                              Dismiss
                            </Button>
                          </div>
                        ) : finding.resolution_reason ? (
                          <p className="mt-1 text-xs text-muted-foreground">
                            Reason: {finding.resolution_reason}
                          </p>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
