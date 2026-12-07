// Typed access to the analysis API. Kept beside `api.ts` so the existing
// client stays untouched; it reuses the same cookie-based session and the
// double-submit CSRF header the backend requires for mutations.

import { ApiError } from "./api";

export type EvidenceStatus = "verified" | "unverified" | "rejected" | "interpretive";
export type MatchKind = "exact" | "normalized" | "none";

export type RequirementStatus =
  | "confirmed"
  | "unclear"
  | "missing"
  | "suggested"
  | "assumption"
  | "conflicting"
  | "approved"
  | "rejected"
  | "to_be_confirmed";

export interface Evidence {
  id: string;
  requirement_id: string;
  source_id: string;
  quote: string;
  char_start: number | null;
  char_end: number | null;
  verification_status: EvidenceStatus;
  match_kind: MatchKind;
  source_sha256: string;
  verified_at: string | null;
  created_at: string;
}

export interface Requirement {
  id: string;
  project_id: string;
  analysis_run_id: string;
  statement: string;
  category: string;
  status: RequirementStatus;
  is_explicit: boolean;
  confidence: number | null;
  provenance: string;
  created_at: string;
  updated_at: string;
  reviewed_by_id?: string | null;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  review_note?: string | null;
  converted_from_id?: string | null;
  archived_by_id?: string | null;
  archived_at?: string | null;
  deleted_at?: string | null;
  is_archived?: boolean;
  version: number;
  evidence: Evidence[];
}

export interface AnalysisRun {
  id: string;
  project_id: string;
  source_request_id: string;
  engine: "rule" | "ai" | "hybrid";
  status: "pending" | "running" | "succeeded" | "failed";
  ai_available: boolean;
  notice: string | null;
  requirement_count: number;
  created_at: string;
  requirements: Requirement[];
}

export interface AnalysisList {
  items: AnalysisRun[];
  total: number;
}

const CSRF_COOKIE = "briefready_csrf";
const CSRF_HEADER = "x-csrf-token";

function csrfToken(): string {
  const match = document.cookie.match(
    new RegExp(`(?:^|; )${CSRF_COOKIE}=([^;]*)`),
  );
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = init?.method ?? "GET";
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  if (init?.body) headers.set("Content-Type", "application/json");
  if (method !== "GET") headers.set(CSRF_HEADER, csrfToken());

  const response = await fetch(`/api/v1${path}`, {
    ...init,
    method,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    let code = "INVALID_INPUT";
    let fields: string[] = [];
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") message = body.detail;
      if (typeof body?.code === "string") code = body.code;
      if (Array.isArray(body?.fields)) fields = body.fields;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, code, message, fields);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export interface ProjectSource {
  id: string;
  raw_text: string;
  created_at?: string;
}

interface SourceApiRow {
  id: string;
  raw_text?: string;
  raw_content?: string;
  created_at?: string;
  received_at?: string;
}

/** The preserved client request(s). Accepts a bare array or an `items` envelope. */
export async function listSources(projectId: string): Promise<ProjectSource[]> {
  const body = await request<SourceApiRow[] | { items: SourceApiRow[] }>(
    `/projects/${projectId}/sources`,
  );
  const rows = Array.isArray(body) ? body : (body.items ?? []);
  return rows.map((row) => ({
    id: row.id,
    raw_text: row.raw_text ?? row.raw_content ?? "",
    created_at: row.created_at ?? row.received_at,
  }));
}

export function listAnalyses(projectId: string): Promise<AnalysisList> {
  return request<AnalysisList>(`/projects/${projectId}/analysis`);
}

export function getAnalysis(
  analysisId: string,
  includeArchived: boolean = false,
): Promise<AnalysisRun> {
  const qs = includeArchived ? "?include_archived=true" : "";
  return request<AnalysisRun>(`/analysis/${analysisId}${qs}`);
}

export function getRequirement(requirementId: string): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}`);
}

export function archiveRequirement(requirementId: string, version: number): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}/archive?version=${version}`, {
    method: "POST",
  });
}

export function restoreRequirement(requirementId: string, version: number): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}/restore?version=${version}`, {
    method: "POST",
  });
}

export function runAnalysis(
  projectId: string,
  sourceId: string,
): Promise<AnalysisRun> {
  return request<AnalysisRun>(`/projects/${projectId}/analysis`, {
    method: "POST",
    body: JSON.stringify({ source_id: sourceId }),
  });
}

export function reverifyRequirement(requirementId: string, version: number): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}/verify?version=${version}`, {
    method: "POST",
  });
}

export function updateRequirement(
  requirementId: string,
  patch: { statement?: string; category?: string; status?: RequirementStatus; version: number },
): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function reviewRequirement(
  requirementId: string,
  action: string,
  note: string | null,
  version: number,
): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}/review`, {
    method: "POST",
    body: JSON.stringify({ action, note, version }),
  });
}

export interface RequirementDecision {
  id: string;
  requirement_id: string;
  action: string;
  previous_status: string;
  new_status: string;
  note: string | null;
  actor: string | null;
  created_at: string;
}


export function listRequirementDecisions(
  requirementId: string,
): Promise<RequirementDecision[]> {
  return request<RequirementDecision[]>(`/requirements/${requirementId}/decisions`);
}

export async function convertRequirement(
  requirementId: string,
  payload: { source_id?: string | null; quote?: string | null; statement?: string | null; note?: string | null; version: number },
): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}/convert`, {
    method: "POST",
    body: JSON.stringify({
      source_id: payload.source_id ?? null,
      quote: payload.quote ?? null,
      statement: payload.statement ?? null,
      note: payload.note ?? null,
      version: payload.version,
    }),
  });
}

export async function requestClarification(
  requirementId: string,
  payload: { question?: string | null; priority?: string; note?: string | null },
): Promise<{ id: string; question: string; status: string }> {
  return request<{ id: string; question: string; status: string }>(
    `/requirements/${requirementId}/clarify`,
    {
      method: "POST",
      body: JSON.stringify({
        question: payload.question ?? null,
        priority: payload.priority ?? "medium",
        note: payload.note ?? null,
      }),
    },
  );
}

export async function replyToQuestion(
  questionId: string,
  text: string,
): Promise<{ question_id: string; source_id: string; reply_text: string; replied_at: string | null }> {
  return request(`/questions/${questionId}/reply`, {
    method: "POST",
    body: JSON.stringify({ text }),
  });
}

export async function getQuestionReply(
  questionId: string,
): Promise<{ question_id: string; source_id: string; reply_text: string; replied_at: string | null }> {
  return request(`/questions/${questionId}/reply`);
}

export async function attachReplyEvidence(
  requirementId: string,
  quote: string,
  sourceId?: string | null,
  note?: string | null,
): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}/reply-evidence`, {
    method: "POST",
    body: JSON.stringify({ quote, source_id: sourceId ?? null, note: note ?? null }),
  });
}

export function createRequirement(
  projectId: string,
  payload: {
    source_id: string;
    analysis_run_id?: string | null;
    statement: string;
    category: string;
    status?: RequirementStatus;
    quote?: string | null;
  },
): Promise<Requirement> {
  return request<Requirement>(`/projects/${projectId}/requirements`, {
    method: "POST",
    body: JSON.stringify({
      source_id: payload.source_id,
      analysis_run_id: payload.analysis_run_id ?? null,
      statement: payload.statement,
      category: payload.category,
      status: payload.status ?? "unclear",
      quote: payload.quote ?? null,
    }),
  });
}

/** The source id of a run, tolerating either field name. */
export interface Brief {
  id: string;
  project_id: string;
  title: string;
  overview: string | null;
  business_objective: string | null;
  target_users: string | null;
  confirmed_deliverables: string[];
  functional_requirements: string[];
  non_functional_requirements: string[];
  technical_requirements: string[];
  design_requirements: string[];
  content_requirements: string[];
  integrations: string[];
  client_responsibilities: string[];
  developer_responsibilities: string[];
  deadlines: string[];
  budget: string[];
  constraints: string[];
  exclusions: string[];
  unclear: string[];
  missing: string[];
  conflicts: string[];
  acceptance_criteria: string[];
  definition_of_done: string[];
  pending_approvals: string[];
  deliverables_checklist: { title: string; done: boolean }[];
  readiness_score: number | null;
  status: string;
  parent_brief_id: string | null;
  stale?: boolean;
  is_stale?: boolean;
  requirements_changed_at?: string | null;
}

export interface ClarificationQuestion {
  id: string;
  question: string;
  priority: string;
  status: string;
  finding_id: string | null;
  answer_options: string[];
}

export async function createBrief(projectId: string): Promise<{ id: string }> {
  return request<{ id: string }>(`/projects/${projectId}/briefs`, { method: "POST" });
}

export function listBriefs(projectId: string): Promise<{ items: { id: string; title: string; status: string; readiness_score: number | null; created_at: string }[] }> {
  return request(`/projects/${projectId}/briefs`);
}

export function getBrief(briefId: string): Promise<Brief> {
  return request<Brief>(`/briefs/${briefId}`);
}

export function updateBrief(briefId: string, patch: Partial<Brief>): Promise<{ id: string }> {
  return request<{ id: string }>(`/briefs/${briefId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function exportBriefUrl(briefId: string, format: "md" | "csv"): string {
  return `/api/v1/briefs/${briefId}/export?format=${format}`;
}

export function generateQuestions(projectId: string): Promise<{ count: number; ids: string[] }> {
  return request<{ count: number; ids: string[] }>(`/projects/${projectId}/questions/generate`, {
    method: "POST",
  });
}

export function listQuestions(projectId: string): Promise<{ items: ClarificationQuestion[] }> {
  return request<{ items: ClarificationQuestion[] }>(`/projects/${projectId}/questions`);
}

export function updateQuestion(questionId: string, patch: { status?: string }): Promise<{ id: string }> {
  return request<{ id: string }>(`/questions/${questionId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function addReply(projectId: string, text: string): Promise<{ source_id: string; analysis_id: string }> {
  return request<{ source_id: string; analysis_id: string }>(`/projects/${projectId}/replies`, {
    method: "POST",
    body: JSON.stringify({ text }),
  });
}

export function createBriefVersion(briefId: string, reason?: string): Promise<{ id: string; version_number: number }> {
  return request<{ id: string; version_number: number }>(`/briefs/${briefId}/versions`, {
    method: "POST",
    body: JSON.stringify({ reason: reason ?? null }),
  });
}

export function listBriefVersions(briefId: string): Promise<{ items: { id: string; version_number: number; status: string; label: string | null; created_at: string; reason: string | null }[] }> {
  return request(`/briefs/${briefId}/versions`);
}

export function getBriefVersion(briefId: string, versionId: string): Promise<{ id: string; version_number: number; status: string; label: string | null; reason: string | null; created_at: string; snapshot: Record<string, unknown> }> {
  return request(`/briefs/${briefId}/versions/${versionId}`);
}

export function compareBriefVersions(briefId: string, left: string, right: string): Promise<{ left: { id: string; version_number: number; status: string; label: string | null; created_at: string }; right: { id: string; version_number: number; status: string; label: string | null; created_at: string }; diff: Record<string, { type: string; [k: string]: unknown }> }> {
  return request(`/briefs/${briefId}/versions/compare?left=${left}&right=${right}`);
}

export function compareRelatedBriefs(leftBriefId: string, rightBriefId: string): Promise<{ left: { brief_id: string; version_id: string | null; version_number: number | null; status: string }; right: { brief_id: string; version_id: string | null; version_number: number | null; status: string }; diff: Record<string, { type: string; [k: string]: unknown }> }> {
  return request(`/brief-compare-related?left_brief=${leftBriefId}&right_brief=${rightBriefId}`);
}

export function createDraftFromBrief(briefId: string): Promise<{ id: string; parent_brief_id: string }> {
  return request<{ id: string; parent_brief_id: string }>(`/briefs/${briefId}/new-draft`, { method: "POST" });
}

export function listBriefDecisions(briefId: string): Promise<{ items: { id: string; action: string; decision_type: string; actor: string | null; reason: string | null; notes: string | null; version_id: string | null; version_number: number | null; from_status: string | null; to_status: string | null; created_at: string }[] }> {
  return request(`/briefs/${briefId}/decisions`);
}

export function approveBrief(briefId: string, action: "approve" | "reject", reason?: string): Promise<{ status: string; version_id: string | null; version_number: number | null }> {
  return request<{ status: string; version_id: string | null; version_number: number | null }>(`/briefs/${briefId}/approve`, {
    method: "POST",
    body: JSON.stringify({ action, reason: reason ?? null }),
  });
}

export function sourceIdOf(run: AnalysisRun): string {
  return (
    run.source_request_id ??
    (run as unknown as { source_id?: string }).source_id ??
    ""
  );
}

export interface ScopeFinding {
  id: string;
  project_id: string;
  source_id: string | null;
  kind: "ambiguity" | "gap" | "conflict" | "risk";
  priority: "blocker" | "high" | "medium" | "low";
  severity: "critical" | "high" | "medium" | "low" | null;
  ambiguity_category: string | null;
  conflict_category: string | null;
  importance: "required" | "recommended" | "optional" | "not_applicable" | null;
  related_requirement_id: string | null;
  requirement_id: string | null;
  reviewed_by_id: string | null;
  reviewed_at: string | null;
  title: string;
  detail: string;
  quote: string | null;
  char_start: number | null;
  char_end: number | null;
  status: "open" | "under_review" | "resolved" | "dismissed";
  resolution_reason: string | null;
  resolved_at: string | null;
  detected_at: string;
  extra: Record<string, unknown> | null;
}

export interface ScopeFindingList {
  items: ScopeFinding[];
  total: number;
  counts: Record<string, number>;
}

export interface ScopeSummary {
  ambiguities: number;
  gaps: number;
  conflicts: number;
  blockers: number;
  open: number;
  resolved: number;
}

export async function detectScope(projectId: string): Promise<ScopeFindingList> {
  return request<ScopeFindingList>(`/projects/${projectId}/scope/detect`, {
    method: "POST",
  });
}

export function listScope(
  projectId: string,
  kind?: string,
  status?: string,
  category?: string,
  severity?: string,
  importance?: string,
  requirementId?: string,
): Promise<ScopeFindingList> {
  const params = new URLSearchParams();
  if (kind) params.set("kind", kind);
  if (status) params.set("status", status);
  if (category) params.set("category", category);
  if (severity) params.set("severity", severity);
  if (importance) params.set("importance", importance);
  if (requirementId) params.set("requirement_id", requirementId);
  const qs = params.toString();
  return request<ScopeFindingList>(
    `/projects/${projectId}/scope${qs ? `?${qs}` : ""}`,
  );
}

export function getScopeFinding(findingId: string): Promise<ScopeFinding> {
  return request<ScopeFinding>(`/scope-findings/${findingId}`);
}

export function reviewScopeFinding(findingId: string): Promise<ScopeFinding> {
  return request<ScopeFinding>(`/scope-findings/${findingId}/review`, {
    method: "POST",
  });
}

export function getScopeSummary(projectId: string): Promise<ScopeSummary> {
  return request<ScopeSummary>(`/projects/${projectId}/scope/summary`);
}

export function resolveScopeFinding(
  findingId: string,
  status: "resolved" | "dismissed" | "not_applicable",
  reason: string,
): Promise<ScopeFinding> {
  return request<ScopeFinding>(`/scope-findings/${findingId}/resolve`, {
    method: "POST",
    body: JSON.stringify({ status, reason }),
  });
}

export function updateScopeFindingImportance(
  findingId: string,
  importance: "required" | "recommended" | "optional" | "not_applicable",
): Promise<ScopeFinding> {
  return request<ScopeFinding>(`/scope-findings/${findingId}/importance`, {
    method: "PATCH",
    body: JSON.stringify({ importance }),
  });
}
