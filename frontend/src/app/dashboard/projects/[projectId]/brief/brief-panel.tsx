"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import { Textarea } from "@/components/ui/textarea";
import {
  acknowledgeBriefWarning,
  approveBrief,
  compareBriefVersions,
  compareRelatedBriefs,
  createBrief,
  createBriefVersion,
  createDraftFromBrief,
  exportBriefUrl,
  generateQuestions,
  getBrief,
  listBriefDecisions,
  listBriefs,
  listBriefVersions,
  listQuestions,
  listScope,
  replyToQuestion,
  addReply,
  updateBrief,
  updateQuestion,
  validateBrief,
  type Brief,
  type BriefItem,
  type BriefProvenance,
  type BriefSection,
  type BriefValidation,
  type ClarificationQuestion,
} from "@/lib/analysis";

interface VersionDiffEntry {
  type: string;
  changed?: unknown;
  left?: unknown;
  right?: unknown;
  added?: unknown;
  removed?: unknown;
  common?: unknown;
}

function diffLines(value: unknown): string[] {
  return Array.isArray(value) ? value.map((entry) => String(entry)) : [];
}

interface VersionSummary {
  id?: string;
  version_number: number | null;
  status: string;
  label: string | null;
  created_at?: string;
}

interface VersionComparison {
  left: VersionSummary;
  right: VersionSummary;
  diff: Record<string, VersionDiffEntry>;
}

interface RelatedBriefComparison {
  left: {
    brief_id: string;
    version_id: string | null;
    version_number: number | null;
    status: string;
  };
  right: {
    brief_id: string;
    version_id: string | null;
    version_number: number | null;
    status: string;
  };
  diff: Record<string, VersionDiffEntry>;
}

const PROVENANCE_BADGES: Record<BriefProvenance, { label: string; className: string }> = {
  verified_fact: { label: "Verified", className: "bg-green-100 text-green-800" },
  client_statement: { label: "Client-provided", className: "bg-blue-100 text-blue-800" },
  assumption: { label: "Assumption", className: "bg-amber-100 text-amber-900" },
  suggestion: { label: "Suggestion · review", className: "bg-purple-100 text-purple-800" },
  finding: { label: "Finding", className: "bg-rose-100 text-rose-800" },
};

export default function BriefPanel({ projectId }: { projectId: string }) {
  const [briefId, setBriefId] = useState<string | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [questions, setQuestions] = useState<ClarificationQuestion[]>([]);
  const [reply, setReply] = useState("");
  const [qReplyText, setQReplyText] = useState("");
  const [replyingQid, setReplyingQid] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [versions, setVersions] = useState<{ id: string; version_number: number; status: string; label: string | null; created_at: string; reason: string | null }[]>([]);
  const [decisions, setDecisions] = useState<{ id: string; action: string; actor: string | null; reason: string | null; version_number: number | null; from_status: string | null; to_status: string | null; created_at: string }[]>([]);
  const [selectedVersions, setSelectedVersions] = useState<string[]>([]);
  const [compareResult, setCompareResult] = useState<VersionComparison | null>(null);
  const [comparing, setComparing] = useState(false);
  const [relatedCompareResult, setRelatedCompareResult] = useState<RelatedBriefComparison | null>(null);
  const [comparingRelated, setComparingRelated] = useState(false);
  const [ackingWarning, setAckingWarning] = useState<string | null>(null);
  const [ackReason, setAckReason] = useState("");
  const [savingAck, setSavingAck] = useState(false);
  const [revalidating, setRevalidating] = useState(false);
  const [editMode, setEditMode] = useState(false);
  const [draft, setDraft] = useState<Brief | null>(null);
  const [saving, setSaving] = useState(false);
  const [scopeDiff, setScopeDiff] = useState<{ before: number; after: number; newIds: string[] } | null>(null);

  const loadLatest = useCallback(async () => {
    setLoading(true);
    try {
      const list = await listBriefs(projectId);
      if (list.items.length > 0) {
        const id = list.items[0].id;
        setBriefId(id);
        const b = await getBrief(id);
        setBrief(b);
        const qs = await listQuestions(projectId);
        setQuestions(qs.items);
        const vs = await listBriefVersions(id);
        setVersions(vs.items);
        try {
          const ds = await listBriefDecisions(id);
          setDecisions(ds.items);
        } catch {
          setDecisions([]);
        }
      } else {
        setBrief(null);
        setBriefId(null);
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load brief");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadLatest();
  }, [loadLatest]);

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      const { id } = await createBrief(projectId);
      await generateQuestions(projectId);
      setBriefId(id);
      const b = await getBrief(id);
      setBrief(b);
      const qs = await listQuestions(projectId);
      setQuestions(qs.items);
      toast.success("Brief generated");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not generate brief");
    } finally {
      setGenerating(false);
    }
  };

  const handleReply = async () => {
    if (reply.trim().length < 20) {
      toast.error("Reply must be at least 20 characters");
      return;
    }
    setSending(true);
    try {
      const before = await listScope(projectId);
      const beforeIds = new Set(before.items.map((f) => f.id));
      await addReply(projectId, reply.trim());
      const after = await listScope(projectId);
      const newIds = after.items.map((f) => f.id).filter((id) => !beforeIds.has(id));
      setScopeDiff({
        before: before.items.length,
        after: after.items.length,
        newIds,
      });
      toast.success("Reply recorded and re-analysed");
      setReply("");
      await loadLatest();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not send reply");
    } finally {
      setSending(false);
    }
  };

  const startEdit = async () => {
    if (!brief) return;
    if (brief.status === "approved" || brief.status === "superseded") {
      try {
        const { id } = await createDraftFromBrief(brief.id);
        const b = await getBrief(id);
        setBriefId(id);
        setBrief(b);
        const vs = await listBriefVersions(id);
        setVersions(vs.items);
        setDraft({ ...b });
        setEditMode(true);
        toast.success("New draft created from approved brief");
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Could not create draft");
      }
      return;
    }
    setDraft({ ...brief });
    setEditMode(true);
  };

  const cancelEdit = () => {
    setDraft(null);
    setEditMode(false);
  };

  const handleSaveEdit = async () => {
    if (!brief || !draft) return;
    setSaving(true);
    try {
      // Only editable content is sent: status must go through the approval workflow.
      await updateBrief(brief.id, {
        title: draft.title,
        overview: draft.overview,
        business_objective: draft.business_objective,
        target_users: draft.target_users,
        confirmed_deliverables: draft.confirmed_deliverables,
        functional_requirements: draft.functional_requirements,
        non_functional_requirements: draft.non_functional_requirements,
        technical_requirements: draft.technical_requirements,
        design_requirements: draft.design_requirements,
        content_requirements: draft.content_requirements,
        integrations: draft.integrations,
        client_responsibilities: draft.client_responsibilities,
        developer_responsibilities: draft.developer_responsibilities,
        deadlines: draft.deadlines,
        budget: draft.budget,
        constraints: draft.constraints,
        exclusions: draft.exclusions,
        unclear: draft.unclear,
        missing: draft.missing,
        conflicts: draft.conflicts,
        acceptance_criteria: draft.acceptance_criteria,
        definition_of_done: draft.definition_of_done,
        pending_approvals: draft.pending_approvals,
        sections: draft.sections,
      });
      const fresh = await getBrief(brief.id);
      setBrief(fresh);
      setEditMode(false);
      setDraft(null);
      toast.success("Brief updated and re-validated");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save");
    } finally {
      setSaving(false);
    }
  };

  const applyValidation = (report: BriefValidation) => {
    setBrief((current) =>
      current
        ? { ...current, validation: report, completeness_score: report.completeness_score }
        : current,
    );
  };

  const handleRevalidate = async () => {
    if (!briefId) return;
    setRevalidating(true);
    try {
      applyValidation(await validateBrief(briefId));
      toast.success("Brief quality re-checked");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not re-check the brief");
    } finally {
      setRevalidating(false);
    }
  };

  const handleAcknowledge = async (warningId: string) => {
    if (!briefId) return;
    setSavingAck(true);
    try {
      applyValidation(await acknowledgeBriefWarning(briefId, warningId, ackReason.trim()));
      setAckingWarning(null);
      setAckReason("");
      toast.success("Warning acknowledged");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not acknowledge the warning");
    } finally {
      setSavingAck(false);
    }
  };

  const updateSectionText = (index: number, value: string) => {
    if (!draft?.sections) return;
    const texts = value
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    const next = draft.sections.map((section, sectionIndex) => {
      if (sectionIndex !== index) return section;
      const items: BriefItem[] = texts.map((text, itemIndex) => {
        const existing = section.items[itemIndex];
        if (existing) return { ...existing, text };
        return {
          text,
          provenance: "client_statement" as const,
          requires_review: true,
          evidence: [],
          requirement_id: null,
          finding_id: null,
          notes: null,
        };
      });
      return { ...section, items };
    });
    setDraft({ ...draft, sections: next });
  };

  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Copied to clipboard");
    } catch {
      toast.error("Could not copy");
    }
  };

  const handleApprove = async (action: "approve" | "reject") => {
    if (!briefId) return;
    try {
      const { status } = await approveBrief(briefId, action);
      toast.success(`Brief ${status}`);
      await loadLatest();
      if (briefId) {
        try {
          const ds = await listBriefDecisions(briefId);
          setDecisions(ds.items);
        } catch {
          /* ignore */
        }
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not update status");
    }
  };

  const handleVersion = async () => {
    if (!briefId) return;
    try {
      const v = await createBriefVersion(briefId, "manual snapshot");
      toast.success(`Version ${v.version_number} saved`);
      const vs = await listBriefVersions(briefId);
      setVersions(vs.items);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not save version");
    }
  };

  const toggleVersionSelect = (id: string) => {
    setSelectedVersions((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length >= 2 ? [prev[1], id] : [...prev, id],
    );
  };

  const handleCompare = async () => {
    if (!briefId || selectedVersions.length !== 2) return;
    setComparing(true);
    try {
      const res = await compareBriefVersions(briefId, selectedVersions[0], selectedVersions[1]);
      setCompareResult(res);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not compare");
    } finally {
      setComparing(false);
    }
  };

  const handleCompareParent = async () => {
    if (!brief?.parent_brief_id) return;
    setComparingRelated(true);
    try {
      const res = await compareRelatedBriefs(brief.parent_brief_id, brief.id);
      setRelatedCompareResult(res);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not compare");
    } finally {
      setComparingRelated(false);
    }
  };

  if (loading) return <p className="text-sm text-muted-foreground">Loading…</p>;

  if (!brief) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Project brief</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-sm text-muted-foreground">
            No brief yet. Generate one from the latest analysis run.
          </p>
          <Button onClick={() => void handleGenerate()} disabled={generating}>
            {generating ? "Generating…" : "Generate brief"}
          </Button>
        </CardContent>
      </Card>
    );
  }

  const renderBriefText = (b: Brief): string => {
    const lines: string[] = [`# ${b.title}`, ""];
    if (b.sections && b.sections.length > 0) {
      for (const s of b.sections) {
        if (s.items.length === 0) continue;
        lines.push(`## ${s.title}`, "");
        for (const item of s.items) {
          const label = PROVENANCE_BADGES[item.provenance] ?? PROVENANCE_BADGES.client_statement;
          lines.push(`- ${item.text} (${label.label})`);
          for (const ref of item.evidence) {
            const where = [
              ref.page ? `page ${ref.page}` : null,
              ref.section ? ref.section : null,
            ]
              .filter(Boolean)
              .join(", ");
            lines.push(
              `  - evidence [${ref.verification_status}]: “${ref.quote}”${where ? ` (${where})` : ""}`,
            );
          }
        }
        lines.push("");
      }
      if (b.validation) lines.push(`Completeness: ${b.validation.completeness_score}/100 — ${b.validation.summary}`, "");
      return lines.join("\n");
    }
    if (b.overview) lines.push(b.overview, "");
    const add = (t: string, v: string | string[] | null) => {
      if (!v || (Array.isArray(v) && v.length === 0)) return;
      lines.push(`## ${t}`);
      if (Array.isArray(v)) v.forEach((x) => lines.push(`- ${x}`));
      else lines.push(String(v));
      lines.push("");
    };
    add("Business objective", b.business_objective);
    add("Confirmed deliverables", b.confirmed_deliverables);
    add("Functional requirements", b.functional_requirements);
    add("Non-functional requirements", b.non_functional_requirements);
    add("Technical requirements", b.technical_requirements);
    add("Design requirements", b.design_requirements);
    add("Content requirements", b.content_requirements);
    add("Integrations", b.integrations);
    add("Client responsibilities", b.client_responsibilities);
    add("Developer responsibilities", b.developer_responsibilities);
    add("Deadlines", b.deadlines);
    add("Budget", b.budget);
    add("Constraints", b.constraints);
    add("Exclusions", b.exclusions);
    add("Unclear", b.unclear);
    add("Missing", b.missing);
    add("Conflicts", b.conflicts);
    add("Acceptance criteria", b.acceptance_criteria);
    add("Definition of done", b.definition_of_done);
    add("Pending approvals", b.pending_approvals);
    return lines.join("\n");
  };

  const renderSections = (sections: BriefSection[]) => (
    <div className="space-y-4">
      {sections.map((s) => (
        <div key={s.key} className="space-y-2">
          <h3 className="text-sm font-semibold">{s.title}</h3>
          {s.items.length === 0 ? (
            <p className="text-xs text-muted-foreground">
              No supported information for this section.
            </p>
          ) : (
            <ul className="space-y-2">
              {s.items.map((item, index) => {
                const badge =
                  PROVENANCE_BADGES[item.provenance] ?? PROVENANCE_BADGES.client_statement;
                return (
                  <li key={`${s.key}-${index}`} className="rounded border p-2 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${badge.className}`}
                      >
                        {badge.label}
                      </span>
                      {item.requires_review ? (
                        <span className="text-[10px] text-amber-700">needs review</span>
                      ) : null}
                    </div>
                    <p className="mt-1 whitespace-pre-wrap">{item.text}</p>
                    {item.notes ? (
                      <p className="mt-1 text-xs text-muted-foreground">{item.notes}</p>
                    ) : null}
                    {item.evidence.length > 0 ? (
                      <details className="mt-1 text-xs text-muted-foreground">
                        <summary className="cursor-pointer">
                          Evidence ({item.evidence.length})
                        </summary>
                        <ul className="mt-1 space-y-1">
                          {item.evidence.map((ref, refIndex) => (
                            <li key={`${s.key}-${index}-${refIndex}`}>
                              <span className="font-medium">{ref.verification_status}</span>
                              {ref.source_label ? ` · ${ref.source_label}` : ""}
                              {ref.page ? ` · page ${ref.page}` : ""}
                              {ref.section ? ` · ${ref.section}` : ""}
                              <blockquote className="border-l pl-2">“{ref.quote}”</blockquote>
                            </li>
                          ))}
                        </ul>
                      </details>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      ))}
    </div>
  );

  const section = (title: string, items: string[] | null | undefined) => {
    if (!items || items.length === 0) return null;
    return (
      <div className="space-y-1">
        <h3 className="text-sm font-semibold">{title}</h3>
        <ul className="list-disc pl-5 text-sm text-muted-foreground">
          {items.map((it, i) => (
            <li key={i}>{it}</li>
          ))}
        </ul>
      </div>
    );
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle>{brief.title}</CardTitle>
          <div className="flex flex-wrap gap-2">
            <span
              className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                brief.status === "approved"
                  ? "bg-green-100 text-green-800"
                  : brief.status === "superseded"
                    ? "bg-gray-200 text-gray-700"
                    : brief.status === "rejected"
                      ? "bg-red-100 text-red-800"
                      : "bg-yellow-100 text-yellow-800"
              }`}
            >
              {brief.status === "approved"
                ? "Approved"
                : brief.status === "superseded"
                  ? "Superseded"
                  : brief.status === "rejected"
                    ? "Rejected"
                    : "Draft"}
            </span>
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs">
              Readiness {brief.readiness_score ?? 0}/100
            </span>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {brief.stale || brief.is_stale ? (
            <div className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              Source requirements changed after this brief was created
              {brief.requirements_changed_at
                ? ` (${new Date(brief.requirements_changed_at).toLocaleString()})`
                : ""}. This brief may be stale; create a new draft to incorporate the latest requirements.
            </div>
          ) : null}
          <div className="flex flex-wrap gap-2">
            {!editMode ? (
              <Button variant="outline" size="sm" onClick={startEdit}>
                Edit brief
              </Button>
            ) : (
              <>
                <Button size="sm" onClick={() => void handleSaveEdit()} disabled={saving}>
                  {saving ? "Saving…" : "Save"}
                </Button>
                <Button variant="outline" size="sm" onClick={cancelEdit}>
                  Cancel
                </Button>
              </>
            )}
            <Button
              variant="outline"
              size="sm"
              onClick={() => void handleCopy(renderBriefText(brief))}
            >
              Copy brief
            </Button>
          </div>

          {editMode && draft ? (
            draft.sections && draft.sections.length > 0 ? (
              <div className="space-y-3">
                {draft.sections.map((s, index) => (
                  <div key={s.key}>
                    <label className="block text-xs font-medium">{s.title}</label>
                    <Textarea
                      value={s.items.map((item) => item.text).join("\n")}
                      onChange={(e) => updateSectionText(index, e.target.value)}
                      rows={Math.min(8, Math.max(2, s.items.length + 1))}
                    />
                  </div>
                ))}
                <p className="text-xs text-muted-foreground">
                  One statement per line. Edited statements keep their evidence only when the text
                  is unchanged; new text is saved as an unverified statement that needs review.
                </p>
              </div>
            ) : (
            <div className="space-y-3">
              <label className="block text-xs font-medium">Overview</label>
              <Textarea
                value={draft.overview ?? ""}
                onChange={(e) => setDraft({ ...draft, overview: e.target.value })}
                rows={3}
              />
              <label className="block text-xs font-medium">Business objective</label>
              <Textarea
                value={draft.business_objective ?? ""}
                onChange={(e) => setDraft({ ...draft, business_objective: e.target.value })}
                rows={2}
              />
              <label className="block text-xs font-medium">Target users</label>
              <Textarea
                value={draft.target_users ?? ""}
                onChange={(e) => setDraft({ ...draft, target_users: e.target.value })}
                rows={2}
              />
              {(
                [
                  ["confirmed_deliverables", "Confirmed deliverables"],
                  ["functional_requirements", "Functional requirements"],
                  ["non_functional_requirements", "Non-functional requirements"],
                  ["technical_requirements", "Technical requirements"],
                  ["design_requirements", "Design requirements"],
                  ["content_requirements", "Content requirements"],
                  ["integrations", "Integrations"],
                  ["client_responsibilities", "Client responsibilities"],
                  ["developer_responsibilities", "Developer responsibilities"],
                  ["deadlines", "Deadlines"],
                  ["budget", "Budget"],
                  ["constraints", "Constraints"],
                  ["exclusions", "Exclusions"],
                  ["unclear", "Unclear"],
                  ["missing", "Missing"],
                  ["conflicts", "Conflicts"],
                  ["acceptance_criteria", "Acceptance criteria"],
                  ["definition_of_done", "Definition of done"],
                  ["pending_approvals", "Pending approvals"],
                ] as [keyof Brief, string][]
              ).map(([key, label]) => (
                <div key={key}>
                  <label className="block text-xs font-medium">{label}</label>
                  <Textarea
                    value={(draft[key] as string[] | null)?.join("\n") ?? ""}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        [key]: e.target.value
                          .split("\n")
                          .map((s) => s.trim())
                          .filter(Boolean),
                      })
                    }
                    rows={3}
                  />
                </div>
              ))}
            </div>
            )
          ) : (
            <>
          {brief.sections && brief.sections.length > 0 ? (
            renderSections(brief.sections)
          ) : (
            <>
              {brief.overview ? (
                <p className="text-sm text-muted-foreground">{brief.overview}</p>
              ) : null}
          {section("Business objective", brief.business_objective ? [brief.business_objective] : null)}
          {section("Confirmed deliverables", brief.confirmed_deliverables)}
          {section("Functional requirements", brief.functional_requirements)}
          {section("Non-functional requirements", brief.non_functional_requirements)}
          {section("Technical requirements", brief.technical_requirements)}
          {section("Design requirements", brief.design_requirements)}
          {section("Content requirements", brief.content_requirements)}
          {section("Integrations", brief.integrations)}
          {section("Client responsibilities", brief.client_responsibilities)}
          {section("Developer responsibilities", brief.developer_responsibilities)}
          {section("Deadlines", brief.deadlines)}
          {section("Budget", brief.budget)}
          {section("Constraints", brief.constraints)}
          {section("Exclusions", brief.exclusions)}
          {section("Unclear", brief.unclear)}
          {section("Missing", brief.missing)}
          {section("Conflicts", brief.conflicts)}
          {section("Acceptance criteria", brief.acceptance_criteria)}
          {section("Definition of done", brief.definition_of_done)}
          {section("Pending approvals", brief.pending_approvals)}
            </>
          )}

          {brief.deliverables_checklist && brief.deliverables_checklist.length > 0 ? (
            <div className="space-y-1">
              <h3 className="text-sm font-semibold">Deliverables checklist</h3>
              <ul className="space-y-1 text-sm">
                {brief.deliverables_checklist.map((d, i) => (
                  <li key={i} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={d.done}
                      disabled={brief.status !== "draft" && brief.status !== "rejected"}
                      onChange={(e) => {
                        const next = [...brief.deliverables_checklist];
                        next[i] = { ...d, done: e.target.checked };
                        setBrief({ ...brief, deliverables_checklist: next });
                        void updateBrief(brief.id, { deliverables_checklist: next });
                      }}
                    />
                    <span>{d.title}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          <div className="flex flex-wrap gap-2 pt-2">
            <a
              href={exportBriefUrl(brief.id, "md")}
              download
              className="inline-flex h-8 items-center rounded-md border border-input bg-background px-3 text-sm font-medium hover:bg-accent"
            >
              Export Markdown
            </a>
            <a
              href={exportBriefUrl(brief.id, "csv")}
              download
              className="inline-flex h-8 items-center rounded-md border border-input bg-background px-3 text-sm font-medium hover:bg-accent"
            >
              Export CSV
            </a>
            <Button variant="outline" size="sm" onClick={() => void handleVersion()}>
              Save version
            </Button>
            {brief.status === "approved" ? (
              <Button variant="outline" size="sm" onClick={() => void startEdit()}>
                New draft from approved
              </Button>
            ) : null}
            {brief.parent_brief_id ? (
              <Button variant="outline" size="sm" onClick={() => void handleCompareParent()} disabled={comparingRelated}>
                {comparingRelated ? "Comparing…" : "Compare with parent approved"}
              </Button>
            ) : null}
            <Button size="sm" onClick={() => void handleApprove("approve")}>
              Submit for approval
            </Button>
            <Button variant="destructive" size="sm" onClick={() => void handleApprove("reject")}>
              Reject
            </Button>
            <Button variant="outline" size="sm" onClick={() => void handleGenerate()}>
              Regenerate
            </Button>
          </div>
          </>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Brief quality</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {brief.validation ? (
            <>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span
                  className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                    brief.validation.status === "ready_for_review"
                      ? "bg-green-100 text-green-800"
                      : brief.validation.status === "needs_review"
                        ? "bg-yellow-100 text-yellow-800"
                        : "bg-red-100 text-red-800"
                  }`}
                >
                  {brief.validation.status === "ready_for_review"
                    ? "Ready for review"
                    : brief.validation.status === "needs_review"
                      ? "Needs review"
                      : "Incomplete"}
                </span>
                <span className="rounded-full bg-muted px-2 py-0.5 text-xs">
                  Completeness {brief.validation.completeness_score}/100
                </span>
              </div>
              <p className="text-sm text-muted-foreground">{brief.validation.summary}</p>
              {brief.validation.coverage ? (
                <p className="text-xs text-muted-foreground">
                  Requirement coverage: {brief.validation.coverage.covered}/
                  {brief.validation.coverage.confirmed_total} confirmed requirements (
                  {brief.validation.coverage.percent}%).
                </p>
              ) : null}
              {brief.validation.warnings.length === 0 ? (
                <p className="text-xs text-muted-foreground">No open warnings.</p>
              ) : (
                <ul className="space-y-2">
                  {brief.validation.warnings.map((warning) => {
                    const acknowledged = (brief.validation?.acknowledgements ?? []).find(
                      (entry) => entry.warning_id === warning.id,
                    );
                    return (
                      <li key={warning.id} className="rounded border p-2 text-sm">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium">{warning.label}</span>
                          <span className="text-xs uppercase text-muted-foreground">
                            {warning.severity}
                          </span>
                        </div>
                        <p className="text-xs text-muted-foreground">{warning.detail}</p>
                        {acknowledged ? (
                          <p className="mt-1 text-xs text-green-700">
                            Acknowledged: {acknowledged.reason}
                          </p>
                        ) : ackingWarning === warning.id ? (
                          <div className="mt-1 space-y-1">
                            <Textarea
                              value={ackReason}
                              onChange={(e) => setAckReason(e.target.value)}
                              rows={2}
                              placeholder="Why is this acceptable? (min 3 characters)"
                            />
                            <div className="flex gap-2">
                              <Button
                                size="xs"
                                onClick={() => void handleAcknowledge(warning.id)}
                                disabled={savingAck}
                              >
                                {savingAck ? "Saving…" : "Save acknowledgement"}
                              </Button>
                              <Button
                                size="xs"
                                variant="outline"
                                onClick={() => {
                                  setAckingWarning(null);
                                  setAckReason("");
                                }}
                              >
                                Cancel
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <Button
                            size="xs"
                            variant="outline"
                            className="mt-1"
                            onClick={() => {
                              setAckingWarning(warning.id);
                              setAckReason("");
                            }}
                          >
                            Acknowledge
                          </Button>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
              <div className="flex flex-wrap gap-2 pt-1">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void handleRevalidate()}
                  disabled={revalidating}
                >
                  {revalidating ? "Re-checking…" : "Re-check quality"}
                </Button>
              </div>
              {brief.generation_meta && typeof brief.generation_meta.engine === "string" ? (
                <p className="text-xs text-muted-foreground">
                  Generated by {String(brief.generation_meta.engine)}
                  {Boolean(brief.generation_meta.embeddings_available)
                    ? " with local semantic grouping"
                    : " without the local embedding model"}{" "}
                  · {String(brief.generation_meta.requirement_count ?? 0)} requirements ·{" "}
                  {String(brief.generation_meta.evidence_count ?? 0)} evidence references
                </p>
              ) : null}
            </>
          ) : (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">
                This brief has no quality report yet.
              </p>
              <Button
                size="sm"
                variant="outline"
                onClick={() => void handleRevalidate()}
                disabled={revalidating}
              >
                {revalidating ? "Checking…" : "Check quality"}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Readiness</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="flex items-center justify-between">
            <span className="font-semibold">Overall</span>
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs">{brief.readiness_score ?? 0}/100</span>
          </div>
          {brief.readiness_breakdown?.dimensions ? (
            <ul className="space-y-2">
              {Object.entries(brief.readiness_breakdown.dimensions).map(([key, val]) => (
                <li key={key} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span>{key.replace(/_/g, " ")}</span>
                    <span>{Math.round((val as number) * 100)}%</span>
                  </div>
                  <div className="h-2 rounded bg-muted">
                    <div className="h-2 rounded bg-primary" style={{ width: `${Math.round((val as number) * 100)}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">No breakdown available.</p>
          )}
          {brief.readiness_breakdown?.deductions && brief.readiness_breakdown.deductions.length > 0 ? (
            <div className="space-y-1">
              <p className="text-xs font-semibold">Deductions</p>
              <ul className="list-disc pl-5 text-xs text-muted-foreground">
                {brief.readiness_breakdown.deductions.map((d, i) => (
                  <li key={i}>{d}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Clarification questions</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {questions.length === 0 ? (
            <p className="text-sm text-muted-foreground">No questions yet.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {questions.map((q) => (
                <li key={q.id} className="rounded border p-2">
                  <div className="flex items-center justify-between gap-2">
                    <span>{q.question}</span>
                    <div className="flex gap-1">
                      <Button
                        size="xs"
                        variant="outline"
                        onClick={() => void handleCopy(q.question)}
                      >
                        Copy
                      </Button>
                      <Button
                        size="xs"
                        variant="outline"
                        onClick={async () => {
                          await updateQuestion(q.id, { status: q.status === "open" ? "resolved" : "open" });
                          setQuestions((prev) =>
                            prev.map((x) => (x.id === q.id ? { ...x, status: x.status === "open" ? "resolved" : "open" } : x)),
                          );
                        }}
                      >
                        {q.status === "open" ? "Resolve" : "Reopen"}
                      </Button>
                    </div>
                  </div>
                  <span className="text-xs text-muted-foreground">{q.priority}</span>
                  {q.answer_options && q.answer_options.length > 0 ? (
                    <div className="mt-1 flex flex-wrap gap-1">
                      {q.answer_options.map((opt, i) => (
                        <span
                          key={i}
                          className="rounded-full border px-2 py-0.5 text-[10px] text-muted-foreground"
                        >
                          {opt}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  <div className="mt-2 space-y-1">
                    {replyingQid === q.id ? (
                      <>
                        <Textarea
                          value={qReplyText}
                          onChange={(e) => setQReplyText(e.target.value)}
                          rows={2}
                          placeholder="Record client reply (min 20 chars)…"
                        />
                        <div className="flex gap-2">
                          <Button
                            size="xs"
                            onClick={async () => {
                              try {
                                await replyToQuestion(q.id, qReplyText.trim());
                                toast.success("Reply recorded");
                                setQReplyText("");
                                setReplyingQid(null);
                              } catch (e) {
                                toast.error(e instanceof Error ? e.message : "Could not record reply");
                              }
                            }}
                          >
                            Save reply
                          </Button>
                          <Button size="xs" variant="outline" onClick={() => { setReplyingQid(null); setQReplyText(""); }}>
                            Cancel
                          </Button>
                        </div>
                      </>
                    ) : (
                      <Button size="xs" variant="outline" onClick={() => setReplyingQid(q.id)}>
                        Record reply
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Client reply</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <Textarea
            value={reply}
            onChange={(e) => setReply(e.target.value)}
            placeholder="Paste the client's reply here (min 20 chars)…"
            rows={4}
          />
          <Button onClick={() => void handleReply()} disabled={sending}>
            {sending ? "Sending…" : "Send reply & re-analyse"}
          </Button>
          {scopeDiff ? (
            <p className="text-xs text-muted-foreground">
              Scope diff: {scopeDiff.before} → {scopeDiff.after} findings
              {scopeDiff.newIds.length > 0
                ? ` (${scopeDiff.newIds.length} new)`
                : " (no new findings)"}
            </p>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Versions</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {versions.length === 0 ? (
            <p className="text-sm text-muted-foreground">No saved versions.</p>
          ) : (
            <>
              <ul className="space-y-1 text-sm">
                {versions.map((v) => (
                  <li key={v.id} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={selectedVersions.includes(v.id)}
                      onChange={() => toggleVersionSelect(v.id)}
                    />
                    <span>
                      v{v.version_number} — {v.status}
                      {v.label ? ` (${v.label})` : ""}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {new Date(v.created_at).toLocaleString()}
                      {v.reason ? ` — ${v.reason}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
              <div className="flex gap-2 pt-1">
                <Button size="sm" variant="outline" onClick={() => void handleCompare()} disabled={comparing || selectedVersions.length !== 2}>
                  {comparing ? "Comparing…" : "Compare selected"}
                </Button>
                {selectedVersions.length > 0 ? (
                  <span className="text-xs text-muted-foreground self-center">
                    {selectedVersions.length}/2 selected
                  </span>
                ) : null}
              </div>
            </>
          )}
        </CardContent>
      </Card>

      {compareResult ? (
        <Card>
          <CardHeader>
            <CardTitle>
              Version comparison: v{compareResult.left.version_number} vs v{compareResult.right.version_number}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {Object.entries(compareResult.diff).map(([field, info]) => {
              const added = diffLines(info.added);
              const removed = diffLines(info.removed);
              const common = diffLines(info.common);
              if (!info.changed && added.length === 0 && removed.length === 0) return null;
              return (
                <div key={field} className="rounded border p-2">
                  <div className="font-semibold">{field}</div>
                  {info.type === "scalar" ? (
                    <div className="space-y-1">
                      <div className="text-red-700">- {String(info.left ?? "(empty)")}</div>
                      <div className="text-green-700">+ {String(info.right ?? "(empty)")}</div>
                    </div>
                  ) : added.length > 0 || removed.length > 0 ? (
                    <div className="space-y-1">
                      {removed.map((x, i) => (
                        <div key={`r${i}`} className="text-red-700">- {x}</div>
                      ))}
                      {added.map((x, i) => (
                        <div key={`a${i}`} className="text-green-700">+ {x}</div>
                      ))}
                      {common.length > 0 ? (
                        <div className="text-muted-foreground">unchanged: {common.length}</div>
                      ) : null}
                    </div>
                  ) : (
                    <div className="text-muted-foreground">changed</div>
                  )}
                </div>
              );
            })}
            <Button variant="outline" size="sm" onClick={() => setCompareResult(null)}>
              Close comparison
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {relatedCompareResult ? (
        <Card>
          <CardHeader>
            <CardTitle>
              Cross-brief comparison: parent vs draft
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {Object.entries(relatedCompareResult.diff).map(([field, info]) => {
              const added = diffLines(info.added);
              const removed = diffLines(info.removed);
              if (!info.changed && added.length === 0 && removed.length === 0) return null;
              return (
                <div key={field} className="rounded border p-2">
                  <div className="font-semibold">{field}</div>
                  {info.type === "scalar" ? (
                    <div className="space-y-1">
                      <div className="text-red-700">- {String(info.left ?? "(empty)")}</div>
                      <div className="text-green-700">+ {String(info.right ?? "(empty)")}</div>
                    </div>
                  ) : added.length > 0 || removed.length > 0 ? (
                    <div className="space-y-1">
                      {removed.map((x, i) => (
                        <div key={`r${i}`} className="text-red-700">- {x}</div>
                      ))}
                      {added.map((x, i) => (
                        <div key={`a${i}`} className="text-green-700">+ {x}</div>
                      ))}
                    </div>
                  ) : (
                    <div className="text-muted-foreground">changed</div>
                  )}
                </div>
              );
            })}
            <Button variant="outline" size="sm" onClick={() => setRelatedCompareResult(null)}>
              Close comparison
            </Button>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Decision history</CardTitle>
        </CardHeader>
        <CardContent>
          {decisions.length === 0 ? (
            <p className="text-sm text-muted-foreground">No decisions recorded.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {decisions.map((d) => (
                <li key={d.id} className="rounded border p-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{d.action}</span>
                    <span className="text-xs text-muted-foreground">
                      {new Date(d.created_at).toLocaleString()}
                    </span>
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {d.actor ? `by ${d.actor}` : ""}
                    {d.version_number ? ` · v${d.version_number}` : ""}
                    {d.from_status || d.to_status
                      ? ` · ${d.from_status ?? "?"} → ${d.to_status ?? "?"}`
                      : ""}
                  </div>
                  {d.reason ? <div className="mt-1 text-xs">{d.reason}</div> : null}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
