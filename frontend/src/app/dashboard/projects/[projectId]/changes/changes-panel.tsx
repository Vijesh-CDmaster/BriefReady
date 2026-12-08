"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import {
  analyseChange,
  applyChangeImpact,
  decideChange,
  getChange,
  listChanges,
  reviewChange,
  type ChangeDetail,
  type ChangeImpactStatus,
  type ChangeReport,
} from "@/lib/analysis";

const STATUS_STYLES: Record<string, string> = {
  detected: "bg-slate-100 text-slate-700",
  analysed: "bg-blue-100 text-blue-800",
  under_review: "bg-amber-100 text-amber-900",
  accepted: "bg-green-100 text-green-800",
  rejected: "bg-red-100 text-red-800",
  changes_requested: "bg-orange-100 text-orange-900",
  applied: "bg-purple-100 text-purple-800",
};

const STATUS_LABELS: Record<ChangeImpactStatus, string> = {
  detected: "Detected",
  analysed: "Impact analysed",
  under_review: "Under review",
  accepted: "Accepted",
  rejected: "Rejected",
  changes_requested: "Changes requested",
  applied: "Applied to draft",
};

const TYPE_STYLES: Record<string, string> = {
  addition: "bg-green-100 text-green-800",
  modification: "bg-blue-100 text-blue-800",
  removal: "bg-red-100 text-red-800",
  reversion: "bg-orange-100 text-orange-900",
};

function formatValue(value: Record<string, unknown> | null): string {
  if (!value) return "—";
  return Object.entries(value)
    .map(([key, item]) => `${key}: ${typeof item === "string" ? item : JSON.stringify(item)}`)
    .join("\n");
}

export default function ChangesPanel({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<ChangeDetail[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ChangeDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [reason, setReason] = useState("");
  const selectedRef = useRef<string | null>(null);

  useEffect(() => {
    selectedRef.current = selectedId;
  }, [selectedId]);

  const load = useCallback(
    async (status?: string, changeType?: string) => {
      setLoading(true);
      try {
        const data = await listChanges(projectId, {
          status: status || undefined,
          changeType: changeType || undefined,
        });
        setItems(data.items);
        setCounts(data.counts);
        if (data.items.length > 0) {
          const keep = selectedRef.current;
          const nextId =
            keep && data.items.some((item) => item.id === keep)
              ? keep
              : data.items[0].id;
          setSelectedId(nextId);
          setDetail(await getChange(nextId));
        } else {
          setSelectedId(null);
          setDetail(null);
        }
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Could not load changes");
      } finally {
        setLoading(false);
      }
    },
    [projectId],
  );

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load(statusFilter, typeFilter);
  }, [statusFilter, typeFilter, load]);

  const select = async (id: string) => {
    setSelectedId(id);
    setReason("");
    try {
      setDetail(await getChange(id));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load the change");
    }
  };

  const run = async (action: () => Promise<ChangeDetail>, success: string) => {
    setBusy(true);
    try {
      const updated = await action();
      setDetail(updated);
      await load(statusFilter, typeFilter);
      toast.success(success);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "The action failed");
    } finally {
      setBusy(false);
    }
  };

  const handleDecision = async (action: "accept" | "reject" | "request_changes") => {
    if (!detail) return;
    if (reason.trim().length < 3) {
      toast.error("A decision requires a reason");
      return;
    }
    await run(
      () => decideChange(detail.id, action, reason.trim()),
      action === "accept"
        ? "Impact accepted"
        : action === "reject"
          ? "Impact rejected"
          : "Changes requested",
    );
    setReason("");
  };

  const handleApply = async () => {
    if (!detail) return;
    setBusy(true);
    try {
      const result = await applyChangeImpact(detail.id);
      toast.success(
        `${result.created_new_draft ? "New draft created and " : ""}applied to ${
          result.applied_sections.length
        } brief section(s)`,
      );
      setDetail(await getChange(detail.id));
      await load(statusFilter, typeFilter);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not apply the update");
    } finally {
      setBusy(false);
    }
  };

  const report: ChangeReport | null = detail?.impact ?? null;
  const canAnalyse =
    detail && ["detected", "analysed", "changes_requested"].includes(detail.status);
  const canReview = detail && ["detected", "analysed"].includes(detail.status);
  const canDecide =
    detail && ["analysed", "under_review"].includes(detail.status);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Change impact</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="h-8 rounded-md border border-input bg-background px-2 text-sm"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
            >
              <option value="">All change types</option>
              {["addition", "modification", "removal", "reversion"].map((type) => (
                <option key={type} value={type}>
                  {type}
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
            <Button size="sm" variant="outline" onClick={() => void load(statusFilter, typeFilter)}>
              Refresh
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-2 text-xs">
            {Object.entries(counts).map(([status, count]) => (
              <span
                key={status}
                className={`rounded-full px-2 py-0.5 ${STATUS_STYLES[status] ?? "bg-muted"}`}
              >
                {STATUS_LABELS[status as ChangeImpactStatus] ?? status}: {count}
              </span>
            ))}
            <span className="rounded-full bg-muted px-2 py-0.5">{items.length} shown</span>
          </div>

          {loading ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
          {!loading && items.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No changes recorded yet. Edits to requirements, dependencies, clarifications
              and project details are tracked automatically.
            </p>
          ) : null}

          <ul className="space-y-2">
            {items.map((change) => (
              <li key={change.id}>
                <button
                  type="button"
                  onClick={() => void select(change.id)}
                  className={`w-full rounded-lg border p-3 text-left text-sm transition-colors hover:bg-muted/40 ${
                    change.id === selectedId ? "border-foreground/30 bg-muted/40" : "border-border"
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                        TYPE_STYLES[change.change_type] ?? "bg-muted"
                      }`}
                    >
                      {change.change_type}
                    </span>
                    <span className="rounded-full bg-muted px-2 py-0.5 text-[10px]">
                      {change.entity_type}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                        STATUS_STYLES[change.status] ?? "bg-muted"
                      }`}
                    >
                      {STATUS_LABELS[change.status] ?? change.status}
                    </span>
                  </div>
                  <p className="mt-1 font-medium">
                    {change.impact?.change_summary ??
                      change.requirement_statement ??
                      `${change.entity_type} ${change.change_type}`}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {change.author ?? "system"}
                    {change.created_at
                      ? ` · ${new Date(change.created_at).toLocaleString()}`
                      : ""}
                  </p>
                </button>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      {detail ? (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Change details</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary">
                  {STATUS_LABELS[detail.status] ?? detail.status}
                </Badge>
                <Badge variant="outline">{detail.change_type}</Badge>
                <Badge variant="outline">{detail.entity_type}</Badge>
                {detail.field_name ? <Badge variant="outline">{detail.field_name}</Badge> : null}
                {detail.applied_to_brief_id ? (
                  <span className="text-xs text-green-700">
                    Applied to brief {detail.applied_to_brief_id.slice(0, 8)}
                  </span>
                ) : null}
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Previous value</div>
                  <pre className="mt-1 whitespace-pre-wrap break-words text-muted-foreground">
                    {formatValue(detail.previous_value)}
                  </pre>
                </div>
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">New value</div>
                  <pre className="mt-1 whitespace-pre-wrap break-words">
                    {formatValue(detail.new_value)}
                  </pre>
                </div>
              </div>

              <p className="text-xs text-muted-foreground">
                {detail.author ?? "system"} ·{" "}
                {detail.created_at ? new Date(detail.created_at).toLocaleString() : ""}
                {detail.reason ? ` · ${detail.reason}` : ""}
              </p>
              {detail.source_request_id ? (
                <p className="text-xs text-muted-foreground">
                  Source reference: {detail.source_request_id}
                </p>
              ) : null}

              <div className="flex flex-wrap gap-2">
                {canAnalyse ? (
                  <Button
                    size="sm"
                    onClick={() =>
                      void run(() => analyseChange(detail.id), "Impact analysis generated")
                    }
                    disabled={busy}
                  >
                    {detail.status === "changes_requested"
                      ? "Re-run analysis"
                      : "Generate impact analysis"}
                  </Button>
                ) : null}
                {canReview ? (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void run(() => reviewChange(detail.id), "Marked under review")}
                    disabled={busy}
                  >
                    Start owner review
                  </Button>
                ) : null}
              </div>
            </CardContent>
          </Card>

          {canDecide ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Owner decision</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <Textarea
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  rows={2}
                  placeholder="Rationale for the decision (min 3 characters)…"
                />
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => void handleDecision("accept")} disabled={busy}>
                    Accept impact
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void handleDecision("request_changes")}
                    disabled={busy}
                  >
                    Request changes
                  </Button>
                  <Button
                    size="sm"
                    variant="destructive"
                    onClick={() => void handleDecision("reject")}
                    disabled={busy}
                  >
                    Reject impact
                  </Button>
                </div>
                <p className="text-xs text-muted-foreground">
                  Accepting records the decision and unlocks applying the proposed updates
                  to a brief draft. It never changes the approved brief.
                </p>
              </CardContent>
            </Card>
          ) : null}

          {report ? (
            <>
              <Card>
                <CardHeader className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-base">Change impact report</CardTitle>
                  <span className="text-xs text-muted-foreground">
                    Confidence: {report.confidence.level} ({report.confidence.score})
                  </span>
                </CardHeader>
                <CardContent className="space-y-3 text-sm">
                  <p className="font-medium">{report.change_summary}</p>
                  {report.reason ? (
                    <p className="text-xs text-muted-foreground">Reason: {report.reason}</p>
                  ) : null}

                  <div className="grid gap-3 md:grid-cols-2">
                    <div className="rounded border p-2">
                      <div className="text-xs font-semibold">
                        Directly affected requirements ({report.direct_requirements.length})
                      </div>
                      <ul className="mt-1 space-y-1 text-xs">
                        {report.direct_requirements.length === 0 ? (
                          <li className="text-muted-foreground">None recorded.</li>
                        ) : (
                          report.direct_requirements.map((row) => (
                            <li key={row.id} className="rounded bg-muted/40 p-1">
                              <p>{row.statement}</p>
                              <p className="text-muted-foreground">
                                {row.relationship} · {row.method} · confidence{" "}
                                {Math.round(row.confidence * 100)}% · {row.direction}
                              </p>
                              <p className="text-muted-foreground">{row.confidence_reason}</p>
                            </li>
                          ))
                        )}
                      </ul>
                    </div>
                    <div className="rounded border p-2">
                      <div className="text-xs font-semibold">
                        Indirectly affected ({report.indirect_requirements.length})
                      </div>
                      <ul className="mt-1 space-y-1 text-xs">
                        {report.indirect_requirements.length === 0 ? (
                          <li className="text-muted-foreground">None recorded.</li>
                        ) : (
                          report.indirect_requirements.map((row) => (
                            <li key={row.id} className="rounded bg-muted/40 p-1">
                              <p>{row.statement}</p>
                              <p className="text-muted-foreground">
                                {row.relationship === "confirmed" ? "confirmed" : "possible"} ·{" "}
                                {row.method} · {Math.round(row.confidence * 100)}%
                              </p>
                              <p className="text-muted-foreground">{row.confidence_reason}</p>
                            </li>
                          ))
                        )}
                      </ul>
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-2 text-xs">
                    <span className="rounded-full bg-muted px-2 py-0.5">
                      {report.dependencies.length} dependency link(s)
                    </span>
                    <span className="rounded-full bg-muted px-2 py-0.5">
                      {report.deliverables.length} deliverable(s)
                    </span>
                    <span className="rounded-full bg-muted px-2 py-0.5">
                      {report.brief.affected_sections.join(", ") || "no sections"}
                    </span>
                    <span className="rounded-full bg-muted px-2 py-0.5">
                      {report.evidence.length} evidence row(s)
                    </span>
                  </div>

                  {report.invalid_dependencies.length > 0 ? (
                    <div className="rounded border border-red-200 bg-red-50 p-2 text-xs">
                      <div className="font-semibold text-red-800">Potentially invalid dependencies</div>
                      <ul className="mt-1 list-disc pl-4">
                        {report.invalid_dependencies.map((row) => (
                          <li key={row.id}>{row.reason}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {report.cycles.length > 0 ? (
                    <div className="rounded border border-orange-200 bg-orange-50 p-2 text-xs">
                      <div className="font-semibold text-orange-900">Circular dependency risk</div>
                      <ul className="mt-1 list-disc pl-4">
                        {report.cycles.map((cycle, index) => (
                          <li key={index}>{cycle.statements.join(" → ")}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {report.brief.section_details.length > 0 ? (
                    <details className="text-xs">
                      <summary className="cursor-pointer">Affected brief content</summary>
                      <ul className="mt-1 space-y-1">
                        {report.brief.section_details.map((section) => (
                          <li key={section.key}>
                            <span className="font-medium">{section.title}</span>
                            <ul className="list-disc pl-4 text-muted-foreground">
                              {section.items.map((text, index) => (
                                <li key={index}>{text}</li>
                              ))}
                            </ul>
                          </li>
                        ))}
                      </ul>
                    </details>
                  ) : null}

                  {report.evidence.some((row) => row.requires_revalidation) ? (
                    <div className="rounded border border-amber-200 bg-amber-50 p-2 text-xs">
                      <div className="font-semibold text-amber-900">Evidence needs revalidation</div>
                      <ul className="mt-1 list-disc pl-4">
                        {report.evidence
                          .filter((row) => row.requires_revalidation)
                          .map((row) => (
                            <li key={row.evidence_id}>
                              “{row.quote}” — {row.warning}
                            </li>
                          ))}
                      </ul>
                    </div>
                  ) : null}

                  <div className="grid gap-3 md:grid-cols-2">
                    <div className="rounded border p-2 text-xs">
                      <div className="font-semibold">Scope impact</div>
                      <ul className="mt-1 list-disc pl-4">
                        {report.scope_impact.map((line, index) => (
                          <li key={index}>{line}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="rounded border p-2 text-xs">
                      <div className="font-semibold">Risk impact</div>
                      <ul className="mt-1 list-disc pl-4">
                        {report.risk_impact.map((row, index) => (
                          <li key={index}>
                            <span className="font-medium">{row.severity}</span>: {row.detail}
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  <div className="rounded border p-2 text-xs">
                    <div className="font-semibold">Effort, timeline and cost</div>
                    <p className="mt-1 text-muted-foreground">{report.estimation.note}</p>
                    <ul className="mt-1 list-disc pl-4 text-muted-foreground">
                      {report.estimation.missing_data.map((item, index) => (
                        <li key={index}>Missing: {item}</li>
                      ))}
                    </ul>
                  </div>

                  <div className="rounded border p-2 text-xs">
                    <div className="font-semibold">Required reviews and approvals</div>
                    <ul className="mt-1 list-disc pl-4">
                      {report.approvals.map((line, index) => (
                        <li key={index}>{line}</li>
                      ))}
                    </ul>
                  </div>

                  <div className="rounded border p-2 text-xs">
                    <div className="font-semibold">Recommended next actions</div>
                    <ul className="mt-1 list-disc pl-4">
                      {report.recommended_actions.map((line, index) => (
                        <li key={index}>{line}</li>
                      ))}
                    </ul>
                  </div>

                  {report.proposed_updates.length > 0 ? (
                    <details className="text-xs" open>
                      <summary className="cursor-pointer">
                        Proposed brief updates ({report.proposed_updates.length})
                      </summary>
                      <ul className="mt-1 space-y-1">
                        {report.proposed_updates.map((update, index) => (
                          <li key={index}>
                            <span className="font-medium">{update.section_key}</span>: {update.text}
                          </li>
                        ))}
                      </ul>
                    </details>
                  ) : null}

                  {detail.status === "accepted" ? (
                    <Button size="sm" variant="outline" onClick={() => void handleApply()} disabled={busy}>
                      Apply to brief draft
                    </Button>
                  ) : null}
                </CardContent>
              </Card>
            </>
          ) : null}

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Decision and audit history</CardTitle>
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
