"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import {
  acceptRisk,
  assessRisk,
  detectRisks,
  getRisk,
  listRisks,
  monitorRisk,
  planRiskMitigation,
  reopenRisk,
  resolveRisk,
  reviewRisk,
  type RiskItem,
  type RiskListResponse,
  type RiskSummary,
} from "@/lib/analysis";

const SEVERITY_STYLES: Record<string, string> = {
  critical: "bg-red-100 text-red-800",
  high: "bg-orange-100 text-orange-900",
  medium: "bg-yellow-100 text-yellow-800",
  low: "bg-slate-100 text-slate-700",
  unknown: "bg-gray-200 text-gray-700",
};

const STATUS_STYLES: Record<string, string> = {
  detected: "bg-slate-100 text-slate-700",
  assessed: "bg-blue-100 text-blue-800",
  under_review: "bg-amber-100 text-amber-900",
  mitigation_planned: "bg-indigo-100 text-indigo-800",
  monitoring: "bg-cyan-100 text-cyan-800",
  resolved: "bg-green-100 text-green-800",
  accepted: "bg-purple-100 text-purple-800",
  reopened: "bg-orange-100 text-orange-900",
};

const STATUS_LABELS: Record<string, string> = {
  detected: "Detected",
  assessed: "Assessed",
  under_review: "Under review",
  mitigation_planned: "Mitigation planned",
  monitoring: "Monitoring",
  resolved: "Resolved",
  accepted: "Accepted",
  reopened: "Reopened",
};

const CATEGORIES = [
  "requirements",
  "evidence",
  "clarification",
  "scope",
  "dependencies",
  "brief",
  "change",
  "findings",
];

const EMPTY_SUMMARY: RiskSummary = {
  total: 0,
  active_total: 0,
  by_severity: {},
  by_status: {},
  by_category: {},
  trend: {
    window_days: 30,
    opened_last_window: 0,
    resolved_last_window: 0,
    direction: "stable",
    active_total: 0,
    resolved_total: 0,
    accepted_total: 0,
  },
  priority_risk_ids: [],
};

export default function RisksPanel({ projectId }: { projectId: string }) {
  const [data, setData] = useState<RiskListResponse>({
    items: [],
    total: 0,
    summary: EMPTY_SUMMARY,
  });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<RiskItem | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [plan, setPlan] = useState("");
  const selectedRef = useRef<string | null>(null);

  useEffect(() => {
    selectedRef.current = selectedId;
  }, [selectedId]);

  const load = useCallback(
    async (filters?: { category?: string; status?: string; severity?: string }) => {
      setLoading(true);
      try {
        const response = await listRisks(projectId, filters);
        setData(response);
        if (response.items.length > 0) {
          const keep = selectedRef.current;
          const nextId =
            keep && response.items.some((item) => item.id === keep)
              ? keep
              : response.items[0].id;
          setSelectedId(nextId);
          setDetail(await getRisk(nextId));
        } else {
          setSelectedId(null);
          setDetail(null);
        }
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Could not load risks");
      } finally {
        setLoading(false);
      }
    },
    [projectId],
  );

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load({
      category: categoryFilter || undefined,
      status: statusFilter || undefined,
      severity: severityFilter || undefined,
    });
  }, [categoryFilter, statusFilter, severityFilter, load]);

  const refreshFilters = () =>
    load({
      category: categoryFilter || undefined,
      status: statusFilter || undefined,
      severity: severityFilter || undefined,
    });

  const select = async (id: string) => {
    setSelectedId(id);
    setReason("");
    setNote("");
    setPlan("");
    try {
      setDetail(await getRisk(id));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load the risk");
    }
  };

  const run = async (action: () => Promise<RiskItem>, message: string) => {
    setBusy(true);
    try {
      const updated = await action();
      setDetail(updated);
      await refreshFilters();
      toast.success(message);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "The action failed");
    } finally {
      setBusy(false);
    }
  };

  const handleDetect = async () => {
    setBusy(true);
    try {
      const result = await detectRisks(projectId);
      toast.success(
        result.created === 0
          ? `No new risks (${result.refreshed} refreshed)`
          : `${result.created} new risk(s), ${result.refreshed} refreshed, ${result.reopened} reopened`,
      );
      await refreshFilters();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not run risk detection");
    } finally {
      setBusy(false);
    }
  };

  const requireReason = (): string | null => {
    if (reason.trim().length < 3) {
      toast.error("A decision requires a reason");
      return null;
    }
    return reason.trim();
  };

  const handleMitigation = async () => {
    if (!detail) return;
    const links: { type: string; label: string; path?: string; id?: string }[] = [];
    if (detail.clarification_id) {
      links.push({
        type: "clarifications",
        label: "Clarification question",
        path: `/dashboard/projects/${projectId}/clarifications`,
      });
    }
    if (detail.change_id) {
      links.push({
        type: "changes",
        label: "Change impact",
        path: `/dashboard/projects/${projectId}/changes`,
      });
    }
    if (detail.brief_id) {
      links.push({
        type: "brief",
        id: detail.brief_id,
        label: "Brief review",
        path: `/dashboard/projects/${projectId}/brief`,
      });
    }
    if (plan.trim().length < 10) {
      toast.error("Describe the mitigation in at least 10 characters");
      return;
    }
    await run(
      () => planRiskMitigation(detail.id, plan, links),
      "Mitigation plan saved",
    );
  };

  const summary = data.summary ?? EMPTY_SUMMARY;
  const active = detail ? !["resolved", "accepted"].includes(detail.status) : false;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Project risks</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="h-8 rounded-md border border-input bg-background px-2 text-sm"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
            >
              <option value="">All categories</option>
              {CATEGORIES.map((category) => (
                <option key={category} value={category}>
                  {category}
                </option>
              ))}
            </select>
            <select
              className="h-8 rounded-md border border-input bg-background px-2 text-sm"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
            >
              <option value="">All severities</option>
              {["critical", "high", "medium", "low", "unknown"].map((severity) => (
                <option key={severity} value={severity}>
                  {severity}
                </option>
              ))}
            </select>
            <select
              className="h-8 rounded-md border border-input bg-background px-2 text-sm"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              {Object.entries(STATUS_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <Button size="sm" variant="outline" onClick={() => void handleDetect()} disabled={busy}>
              {busy ? "Working…" : "Detect risks"}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-2 text-xs">
            <span className="rounded-full bg-muted px-2 py-0.5">
              Active: {summary.active_total}
            </span>
            {["critical", "high", "medium", "low", "unknown"].map((severity) => (
              <span
                key={severity}
                className={`rounded-full px-2 py-0.5 ${SEVERITY_STYLES[severity]}`}
              >
                {severity}: {summary.by_severity[severity] ?? 0}
              </span>
            ))}
            <span className="rounded-full bg-muted px-2 py-0.5">
              Trend: {summary.trend.direction} ({summary.trend.opened_last_window} opened /{" "}
              {summary.trend.resolved_last_window} resolved in {summary.trend.window_days}d)
            </span>
          </div>

          {Object.keys(summary.by_category).length > 0 ? (
            <div className="flex flex-wrap gap-2 text-[11px] text-muted-foreground">
              {Object.entries(summary.by_category).map(([category, count]) => (
                <span key={category} className="rounded-full border px-2 py-0.5">
                  {category}: {count}
                </span>
              ))}
            </div>
          ) : null}

          {loading ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
          {!loading && data.items.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No risks recorded yet. Run detection to derive risks from requirements,
              findings, dependencies, clarifications, the brief and change history.
            </p>
          ) : null}

          <ul className="space-y-2">
            {data.items.map((risk) => (
              <li key={risk.id}>
                <button
                  type="button"
                  onClick={() => void select(risk.id)}
                  className={`w-full rounded-lg border p-3 text-left text-sm transition-colors hover:bg-muted/40 ${
                    risk.id === selectedId ? "border-foreground/30 bg-muted/40" : "border-border"
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                        SEVERITY_STYLES[risk.severity] ?? "bg-muted"
                      }`}
                    >
                      {risk.severity}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                        STATUS_STYLES[risk.status] ?? "bg-muted"
                      }`}
                    >
                      {STATUS_LABELS[risk.status] ?? risk.status}
                    </span>
                    <span className="rounded-full bg-muted px-2 py-0.5 text-[10px]">
                      {risk.category}
                    </span>
                    <span className="text-[10px] text-muted-foreground">
                      {risk.score === null ? "not scored" : `score ${risk.score}`} · confidence{" "}
                      {risk.confidence}
                    </span>
                  </div>
                  <p className="mt-1 font-medium">{risk.title}</p>
                  <p className="mt-1 text-xs text-muted-foreground">{risk.description}</p>
                </button>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      {detail ? (
        <>
          <Card>
            <CardHeader className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="text-base">{detail.title}</CardTitle>
              <span className="text-xs text-muted-foreground">
                {detail.owner.name ? `Owner: ${detail.owner.name}` : "No owner assigned"}
              </span>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary">{STATUS_LABELS[detail.status] ?? detail.status}</Badge>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                    SEVERITY_STYLES[detail.severity] ?? "bg-muted"
                  }`}
                >
                  {detail.severity}
                </span>
                <Badge variant="outline">{detail.category}</Badge>
                <Badge variant="outline">{detail.source_kind.replaceAll("_", " ")}</Badge>
                <span className="text-xs text-muted-foreground">
                  Likelihood {detail.likelihood} · Impact {detail.impact} · Priority{" "}
                  {detail.priority}
                </span>
              </div>

              <p>{detail.description}</p>
              <p className="text-muted-foreground">{detail.explanation}</p>
              {detail.root_cause ? (
                <p className="text-xs text-muted-foreground">Root cause: {detail.root_cause}</p>
              ) : null}

              <div className="rounded border p-2 text-xs">
                <div className="font-semibold">Scoring</div>
                {detail.scoring ? (
                  <>
                    <p className="mt-1 text-muted-foreground">
                      {detail.scoring.factors.likelihood} ({detail.scoring.factors.likelihood_score ?? "?"}) ×{" "}
                      {detail.scoring.factors.impact} ({detail.scoring.factors.impact_score ?? "?"}) ={" "}
                      {detail.score === null ? "not scored" : detail.score}
                    </p>
                    <p className="text-muted-foreground">{detail.scoring.note}</p>
                    <p className="text-muted-foreground">
                      Confidence: {detail.confidence} — {detail.confidence_reason}
                    </p>
                    {detail.scoring.missing_data.length > 0 ? (
                      <p className="text-amber-800">
                        Missing data: {detail.scoring.missing_data.join(", ")}
                      </p>
                    ) : null}
                  </>
                ) : (
                  <p className="mt-1 text-muted-foreground">No scoring record.</p>
                )}
              </div>

              {detail.affected_requirements.length > 0 ? (
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Affected requirements</div>
                  <ul className="mt-1 list-disc pl-4">
                    {detail.affected_requirements.map((requirement) => (
                      <li key={requirement.id}>
                        {requirement.statement}{" "}
                        <span className="text-muted-foreground">
                          ({requirement.status}, {requirement.category})
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {detail.evidence_refs.length > 0 ? (
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Evidence</div>
                  <ul className="mt-1 space-y-1">
                    {detail.evidence_refs.map((evidence, index) => (
                      <li key={index}>
                        “{evidence.quote}”{" "}
                        <span className="text-muted-foreground">
                          ({evidence.verification_status})
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {detail.recommendation ? (
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Recommended mitigation</div>
                  <p className="mt-1">{detail.recommendation.summary}</p>
                  <ul className="mt-1 list-disc pl-4 text-muted-foreground">
                    {detail.recommendation.steps.map((step, index) => (
                      <li key={index}>{step}</li>
                    ))}
                  </ul>
                  {detail.recommendation.links.length > 0 ? (
                    <div className="mt-1 flex flex-wrap gap-2">
                      {detail.recommendation.links.map((link, index) =>
                        link.path ? (
                          <a
                            key={index}
                            className="rounded-full border px-2 py-0.5 underline-offset-2 hover:underline"
                            href={link.path}
                          >
                            {link.label}
                          </a>
                        ) : (
                          <span key={index} className="rounded-full border px-2 py-0.5">
                            {link.label}
                          </span>
                        ),
                      )}
                    </div>
                  ) : null}
                </div>
              ) : null}

              {detail.mitigation.plan ? (
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Mitigation plan</div>
                  <p className="mt-1 whitespace-pre-wrap">{detail.mitigation.plan}</p>
                  <p className="mt-1 text-muted-foreground">
                    {detail.mitigation.planned_by ?? "unknown"} ·{" "}
                    {detail.mitigation.planned_at
                      ? new Date(detail.mitigation.planned_at).toLocaleString()
                      : ""}
                  </p>
                </div>
              ) : null}

              {detail.related_risks.length > 0 ? (
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Related risks</div>
                  <ul className="mt-1 space-y-1">
                    {detail.related_risks.map((related) => (
                      <li key={related.id}>
                        <span className="font-medium">{related.title}</span>{" "}
                        <span className="text-muted-foreground">
                          ({related.relationship}, confidence{" "}
                          {Math.round(related.confidence * 100)}%) — {related.reason}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {detail.propagation.length > 0 ? (
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Dependency propagation</div>
                  <ul className="mt-1 list-disc pl-4">
                    {detail.propagation.map((row) => (
                      <li key={row.requirement_id}>{row.statement}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {detail.escalation.length > 0 ? (
                <div className="rounded border border-amber-200 bg-amber-50 p-2 text-xs">
                  <div className="font-semibold text-amber-900">Escalation</div>
                  <ul className="mt-1 list-disc pl-4">
                    {detail.escalation.map((line, index) => (
                      <li key={index}>{line}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Lifecycle controls</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="flex flex-wrap gap-2">
                {["detected", "reopened", "assessed"].includes(detail.status) ? (
                  <Button
                    size="sm"
                    onClick={() => void run(() => assessRisk(detail.id), "Risk assessed")}
                    disabled={busy}
                  >
                    Assess
                  </Button>
                ) : null}
                {["detected", "reopened", "assessed"].includes(detail.status) ? (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      void run(() => reviewRisk(detail.id, note), "Risk moved under review")
                    }
                    disabled={busy}
                  >
                    Start review
                  </Button>
                ) : null}
                {detail.status === "mitigation_planned" ? (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void monitorRisk(detail.id)}
                    disabled={busy}
                  >
                    Start monitoring
                  </Button>
                ) : null}
                {["under_review", "mitigation_planned", "monitoring"].includes(detail.status) ? (
                  <>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        const value = requireReason();
                        if (value) void run(() => resolveRisk(detail.id, value), "Risk resolved");
                      }}
                      disabled={busy}
                    >
                      Resolve
                    </Button>
                    <Button
                      size="sm"
                      variant="destructive"
                      onClick={() => {
                        const value = requireReason();
                        if (value) void run(() => acceptRisk(detail.id, value), "Risk accepted");
                      }}
                      disabled={busy}
                    >
                      Accept risk
                    </Button>
                  </>
                ) : null}
                {["resolved", "accepted", "monitoring"].includes(detail.status) ? (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      const value = requireReason();
                      if (value) void run(() => reopenRisk(detail.id, value), "Risk reopened");
                    }}
                    disabled={busy}
                  >
                    Reopen
                  </Button>
                ) : null}
              </div>

              <Textarea
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={2}
                placeholder="Reason for resolving, accepting or reopening (min 3 characters)…"
              />

              <div className="space-y-2 border-t pt-3">
                <label className="block text-xs font-medium">Mitigation plan</label>
                <Textarea
                  value={plan}
                  onChange={(e) => setPlan(e.target.value)}
                  rows={3}
                  placeholder={
                    detail.mitigation.plan ||
                    "Describe the action that reduces this risk (min 10 characters)…"
                  }
                />
                <Button size="sm" variant="outline" onClick={() => void handleMitigation()} disabled={busy}>
                  {detail.mitigation.plan ? "Update mitigation plan" : "Save mitigation plan"}
                </Button>
              </div>

              <div className="space-y-2 border-t pt-3">
                <label className="block text-xs font-medium">Review note</label>
                <Textarea
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  rows={2}
                  placeholder="Optional note recorded when review starts…"
                />
              </div>

              {detail.decision.reason ? (
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Decision</div>
                  <p className="mt-1">{detail.decision.reason}</p>
                  <p className="text-muted-foreground">
                    {detail.decision.decided_by ?? "unknown"} ·{" "}
                    {detail.decision.decided_at
                      ? new Date(detail.decision.decided_at).toLocaleString()
                      : ""}
                  </p>
                </div>
              ) : null}
              {active ? null : (
                <p className="text-xs text-muted-foreground">
                  This risk is closed. Reopen it if the condition returns.
                </p>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Risk history</CardTitle>
            </CardHeader>
            <CardContent>
              {detail.history.length === 0 ? (
                <p className="text-sm text-muted-foreground">No history recorded yet.</p>
              ) : (
                <ul className="space-y-2 text-sm">
                  {detail.history.map((entry) => (
                    <li key={entry.id} className="rounded border p-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium">{entry.action.replaceAll("_", " ")}</span>
                        <span className="text-xs text-muted-foreground">
                          {entry.created_at ? new Date(entry.created_at).toLocaleString() : ""}
                        </span>
                      </div>
                      {entry.reason ? (
                        <div className="mt-1 text-xs text-muted-foreground">{entry.reason}</div>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  );
}
