"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  applyClarificationImpact,
  decideClarification,
  generateClarifications,
  getClarification,
  listClarifications,
  respondToClarification,
  startClarificationReview,
  submitClarification,
  updateClarification,
  type ClarificationDetail,
  type ClarificationStatus,
} from "@/lib/analysis";

const STATUS_STYLES: Record<string, string> = {
  draft: "bg-slate-100 text-slate-700",
  open: "bg-slate-100 text-slate-700",
  pending_client: "bg-blue-100 text-blue-800",
  answered: "bg-purple-100 text-purple-800",
  under_review: "bg-amber-100 text-amber-900",
  accepted: "bg-green-100 text-green-800",
  rejected: "bg-red-100 text-red-800",
  further_clarification: "bg-orange-100 text-orange-900",
  closed: "bg-gray-200 text-gray-700",
  resolved: "bg-green-100 text-green-800",
};

const PRIORITY_STYLES: Record<string, string> = {
  blocker: "bg-red-100 text-red-800",
  high: "bg-orange-100 text-orange-900",
  medium: "bg-yellow-100 text-yellow-800",
  low: "bg-slate-100 text-slate-700",
};

const STATUS_LABELS: Record<ClarificationStatus, string> = {
  draft: "Draft",
  open: "Draft",
  pending_client: "Pending client",
  answered: "Answered",
  under_review: "Under review",
  accepted: "Accepted",
  rejected: "Rejected",
  further_clarification: "Further clarification required",
  closed: "Closed",
  resolved: "Resolved",
};

export default function ClarificationsPanel({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<ClarificationDetail[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ClarificationDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");

  const [editQuestion, setEditQuestion] = useState("");
  const [editWhy, setEditWhy] = useState("");
  const [editImpact, setEditImpact] = useState("");
  const [editFormat, setEditFormat] = useState("");
  const [editPriority, setEditPriority] = useState("medium");
  const [editing, setEditing] = useState(false);
  const selectedRef = useRef<string | null>(null);

  const [responseText, setResponseText] = useState("");
  const [decisionReason, setDecisionReason] = useState("");

  useEffect(() => {
    selectedRef.current = selectedId;
  }, [selectedId]);

  const fillEdit = (item: ClarificationDetail) => {
    setEditQuestion(item.question);
    setEditWhy(item.why_clarification ?? "");
    setEditImpact(item.impact_if_unanswered ?? "");
    setEditFormat(item.suggested_format ?? "");
    setEditPriority(item.priority);
  };

  const load = useCallback(
    async (status?: string) => {
      setLoading(true);
      try {
        const data = await listClarifications(projectId, status || undefined);
        setItems(data.items);
        setCounts(data.counts);
        if (data.items.length > 0) {
          const keep = selectedRef.current;
          const nextId =
            keep && data.items.some((q) => q.id === keep) ? keep : data.items[0].id;
          setSelectedId(nextId);
          const full = await getClarification(nextId);
          setDetail(full);
          fillEdit(full);
        } else {
          setSelectedId(null);
          setDetail(null);
        }
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Could not load clarifications");
      } finally {
        setLoading(false);
      }
    },
    [projectId],
  );

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load(statusFilter);
  }, [statusFilter, load]);

  const select = async (id: string) => {
    setSelectedId(id);
    setEditing(false);
    setDecisionReason("");
    setResponseText("");
    try {
      const full = await getClarification(id);
      setDetail(full);
      fillEdit(full);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load the question");
    }
  };

  const refreshDetail = async (id: string) => {
    setDetail(await getClarification(id));
    await load(statusFilter);
  };

  const handleGenerate = async () => {
    setBusy(true);
    try {
      const result = await generateClarifications(projectId);
      toast.success(
        result.created === 0
          ? "No new clarification questions were needed"
          : `${result.created} clarification question(s) generated`,
      );
      await load(statusFilter);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not generate questions");
    } finally {
      setBusy(false);
    }
  };

  const beginEdit = () => {
    if (!detail) return;
    fillEdit(detail);
    setEditing(true);
  };

  const handleSave = async () => {
    if (!detail) return;
    setBusy(true);
    try {
      const updated = await updateClarification(detail.id, {
        question: editQuestion,
        why_clarification: editWhy,
        impact_if_unanswered: editImpact,
        suggested_format: editFormat,
        priority: editPriority,
      });
      setDetail(updated);
      fillEdit(updated);
      setEditing(false);
      await load(statusFilter);
      toast.success("Question updated");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not update the question");
    } finally {
      setBusy(false);
    }
  };

  const run = async (action: () => Promise<ClarificationDetail>, success: string) => {
    setBusy(true);
    try {
      const updated = await action();
      setDetail(updated);
      await load(statusFilter);
      toast.success(success);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "The action failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRespond = async (state: "answered" | "unknown") => {
    if (!detail) return;
    setBusy(true);
    try {
      const updated = await respondToClarification(detail.id, responseText, state);
      setDetail(updated);
      setResponseText("");
      await load(statusFilter);
      toast.success(state === "unknown" ? "Unknown answer recorded" : "Client answer recorded");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not record the answer");
    } finally {
      setBusy(false);
    }
  };

  const handleDecision = async (action: "accept" | "reject" | "request_clarification") => {
    if (!detail) return;
    if (decisionReason.trim().length < 3) {
      toast.error("A decision requires a reason");
      return;
    }
    await run(
      () => decideClarification(detail.id, action, decisionReason.trim()),
      action === "accept"
        ? "Answer accepted; impact analysis produced"
        : action === "reject"
          ? "Answer rejected"
          : "Further clarification requested",
    );
    setDecisionReason("");
  };

  const handleApply = async () => {
    if (!detail) return;
    setBusy(true);
    try {
      const result = await applyClarificationImpact(detail.id);
      toast.success(
        `${result.created_new_draft ? "New draft created and " : ""}applied to ${
          result.applied_sections.length
        } brief section(s)`,
      );
      await refreshDetail(detail.id);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not apply the update");
    } finally {
      setBusy(false);
    }
  };

  const canEdit = detail && (detail.status === "draft" || detail.status === "open");
  const canRespond = detail && (detail.status === "pending_client" || detail.status === "further_clarification");
  const canReview = detail && detail.status === "answered";
  const canDecide = detail && (detail.status === "answered" || detail.status === "under_review");
  const impact = detail?.impact ?? null;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Clarification review</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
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
            <Button size="sm" variant="outline" onClick={() => void handleGenerate()} disabled={busy}>
              {busy ? "Working…" : "Generate questions"}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-2 text-xs">
            {Object.entries(counts).map(([status, count]) => (
              <span key={status} className={`rounded-full px-2 py-0.5 ${STATUS_STYLES[status] ?? "bg-muted"}`}>
                {STATUS_LABELS[status as ClarificationStatus] ?? status}: {count}
              </span>
            ))}
            <span className="rounded-full bg-muted px-2 py-0.5">{items.length} shown</span>
          </div>

          {loading ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
          {!loading && items.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No clarification questions yet. Generate them after analysing the request.
            </p>
          ) : null}

          <ul className="space-y-2">
            {items.map((q) => (
              <li key={q.id}>
                <button
                  type="button"
                  onClick={() => void select(q.id)}
                  className={`w-full rounded-lg border p-3 text-left text-sm transition-colors hover:bg-muted/40 ${
                    q.id === selectedId ? "border-foreground/30 bg-muted/40" : "border-border"
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${STATUS_STYLES[q.status] ?? "bg-muted"}`}>
                      {STATUS_LABELS[q.status] ?? q.status}
                    </span>
                    <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${PRIORITY_STYLES[q.priority] ?? "bg-muted"}`}>
                      {q.priority}
                    </span>
                    {q.response_state === "unknown" ? (
                      <span className="rounded-full bg-orange-100 px-2 py-0.5 text-[10px] text-orange-900">
                        client doesn&apos;t know
                      </span>
                    ) : null}
                  </div>
                  <p className="mt-1 font-medium">{q.question}</p>
                  {q.why_clarification ? (
                    <p className="mt-1 text-xs text-muted-foreground">{q.why_clarification}</p>
                  ) : null}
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
              <CardTitle className="text-base">Question details</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary">{STATUS_LABELS[detail.status] ?? detail.status}</Badge>
                <Badge variant="outline">Priority: {detail.priority}</Badge>
                {detail.decided_at ? (
                  <span className="text-xs text-muted-foreground">
                    Decided {new Date(detail.decided_at).toLocaleString()}
                  </span>
                ) : null}
              </div>

              {canEdit && editing ? (
                <div className="space-y-2">
                  <label className="block text-xs font-medium">Question</label>
                  <Textarea value={editQuestion} onChange={(e) => setEditQuestion(e.target.value)} rows={3} />
                  <label className="block text-xs font-medium">Why clarification is needed</label>
                  <Textarea value={editWhy} onChange={(e) => setEditWhy(e.target.value)} rows={2} />
                  <label className="block text-xs font-medium">Impact if unanswered</label>
                  <Textarea value={editImpact} onChange={(e) => setEditImpact(e.target.value)} rows={2} />
                  <label className="block text-xs font-medium">Suggested answer format</label>
                  <Input value={editFormat} onChange={(e) => setEditFormat(e.target.value)} />
                  <label className="block text-xs font-medium">Priority</label>
                  <select
                    className="h-9 rounded-md border border-input bg-background px-2 text-sm"
                    value={editPriority}
                    onChange={(e) => setEditPriority(e.target.value)}
                  >
                    {["blocker", "high", "medium", "low"].map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button size="sm" onClick={() => void handleSave()} disabled={busy}>
                      Save question
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => setEditing(false)} disabled={busy}>
                      Cancel
                    </Button>
                  </div>
                </div>
              ) : canEdit ? (
                <div className="space-y-2">
                  <p className="font-medium">{detail.question}</p>
                  {editWhy ? (
                    <p className="text-muted-foreground">Why: {editWhy}</p>
                  ) : null}
                  {editImpact ? (
                    <p className="text-muted-foreground">If unanswered: {editImpact}</p>
                  ) : null}
                  {editFormat ? (
                    <p className="text-xs text-muted-foreground">Answer format: {editFormat}</p>
                  ) : null}
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Button size="sm" variant="outline" onClick={beginEdit} disabled={busy}>
                      Edit question
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => void run(() => submitClarification(detail.id), "Sent to the client")}
                      disabled={busy}
                    >
                      Submit to client
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="space-y-1">
                  <p className="font-medium">{detail.question}</p>
                  {detail.why_clarification ? (
                    <p className="text-muted-foreground">Why: {detail.why_clarification}</p>
                  ) : null}
                  {detail.impact_if_unanswered ? (
                    <p className="text-muted-foreground">If unanswered: {detail.impact_if_unanswered}</p>
                  ) : null}
                  {detail.suggested_format ? (
                    <p className="text-xs text-muted-foreground">Answer format: {detail.suggested_format}</p>
                  ) : null}
                </div>
              )}

              <div className="grid gap-3 md:grid-cols-2">
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Related requirement</div>
                  {detail.requirement ? (
                    <>
                      <p className="mt-1">{detail.requirement.statement}</p>
                      <p className="text-muted-foreground">
                        {detail.requirement.status} · {detail.requirement.category} · v{detail.requirement.version}
                      </p>
                      {detail.requirement.evidence.length > 0 ? (
                        <ul className="mt-1 space-y-1">
                          {detail.requirement.evidence.map((ev) => (
                            <li key={ev.id}>
                              <span className="font-medium">{ev.verification_status}</span>
                              <blockquote className="border-l pl-2">“{ev.quote}”</blockquote>
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </>
                  ) : (
                    <p className="mt-1 text-muted-foreground">No linked requirement.</p>
                  )}
                </div>
                <div className="rounded border p-2 text-xs">
                  <div className="font-semibold">Related finding</div>
                  {detail.finding ? (
                    <>
                      <p className="mt-1">
                        {detail.finding.kind}: {detail.finding.title}
                      </p>
                      <p className="text-muted-foreground">{detail.finding.detail}</p>
                    </>
                  ) : (
                    <p className="mt-1 text-muted-foreground">No linked finding.</p>
                  )}
                  {detail.source ? (
                    <p className="mt-2 text-muted-foreground">
                      Source: {detail.source.label ?? detail.source.source} — “{detail.source.excerpt.slice(0, 160)}”
                    </p>
                  ) : null}
                </div>
              </div>
            </CardContent>
          </Card>

          {canRespond ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Client response</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <Textarea
                  value={responseText}
                  onChange={(e) => setResponseText(e.target.value)}
                  rows={4}
                  placeholder="Record the client's answer verbatim (min 20 characters)…"
                />
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => void handleRespond("answered")} disabled={busy}>
                    Record answer
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void handleRespond("unknown")}
                    disabled={busy}
                  >
                    Client doesn&apos;t know
                  </Button>
                </div>
              </CardContent>
            </Card>
          ) : null}

          {canReview ? (
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="outline"
                onClick={() => void run(() => startClarificationReview(detail.id), "Marked under review")}
                disabled={busy}
              >
                Start owner review
              </Button>
            </div>
          ) : null}

          {canDecide ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Owner decision</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <Textarea
                  value={decisionReason}
                  onChange={(e) => setDecisionReason(e.target.value)}
                  rows={2}
                  placeholder="Rationale for accepting, rejecting or asking again (min 3 characters)…"
                />
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => void handleDecision("accept")} disabled={busy}>
                    Accept answer
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => void handleDecision("request_clarification")} disabled={busy}>
                    Request further clarification
                  </Button>
                  <Button size="sm" variant="destructive" onClick={() => void handleDecision("reject")} disabled={busy}>
                    Reject answer
                  </Button>
                </div>
                <p className="text-xs text-muted-foreground">
                  Accepting records a decision and an impact analysis. It does not confirm a
                  requirement and does not change any brief.
                </p>
              </CardContent>
            </Card>
          ) : null}

          {impact ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Change impact</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-sm">
                <p className="text-muted-foreground">{impact.answer_excerpt}</p>
                <ul className="list-disc space-y-1 pl-5 text-xs text-muted-foreground">
                  {impact.explanations.map((line, index) => (
                    <li key={index}>{line}</li>
                  ))}
                </ul>
                <div className="flex flex-wrap gap-2 text-xs">
                  <span className="rounded-full bg-muted px-2 py-0.5">
                    {impact.affected_requirements.length} requirement(s)
                  </span>
                  <span className="rounded-full bg-muted px-2 py-0.5">
                    {impact.affected_findings.length} finding(s)
                  </span>
                  <span className="rounded-full bg-muted px-2 py-0.5">
                    {impact.affected_dependency_ids.length} dependency link(s)
                  </span>
                  <span className="rounded-full bg-muted px-2 py-0.5">
                    {impact.affected_brief_sections.join(", ") || "no sections"}
                  </span>
                </div>
                {impact.proposed_changes.length > 0 ? (
                  <details className="text-xs">
                    <summary className="cursor-pointer">Proposed brief updates</summary>
                    <ul className="mt-1 space-y-1">
                      {impact.proposed_changes.map((change, index) => (
                        <li key={index}>
                          <span className="font-medium">{change.section_key}</span>: {change.text}
                        </li>
                      ))}
                    </ul>
                  </details>
                ) : null}
                {impact.applied_to_brief_id ? (
                  <p className="text-xs text-green-700">
                    Applied to brief {impact.applied_to_brief_id.slice(0, 8)}. An approved brief is
                    copied into a new draft first.
                  </p>
                ) : (
                  <Button size="sm" variant="outline" onClick={() => void handleApply()} disabled={busy}>
                    Apply to brief draft
                  </Button>
                )}
              </CardContent>
            </Card>
          ) : null}

          {detail.responses.length > 0 ? (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">Client responses</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="space-y-2 text-sm">
                  {detail.responses.map((response) => (
                    <li key={response.id} className="rounded border p-2">
                      <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                        <span>
                          {response.answered_by ?? "Client"} · {response.response_state}
                        </span>
                        <span>{new Date(response.created_at).toLocaleString()}</span>
                      </div>
                      <p className="mt-1 whitespace-pre-wrap">{response.text}</p>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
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
                          {new Date(entry.created_at).toLocaleString()}
                        </span>
                      </div>
                      <div className="text-xs text-muted-foreground">{entry.actor ?? "system"}</div>
                      {entry.reason ? <div className="mt-1 text-xs">{entry.reason}</div> : null}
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
