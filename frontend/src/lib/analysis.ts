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
  source_metadata?: Record<string, unknown> | null;
}

interface SourceApiRow {
  id: string;
  raw_text?: string;
  raw_content?: string;
  created_at?: string;
  received_at?: string;
  source_metadata?: Record<string, unknown> | null;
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
    source_metadata: (row as { source_metadata?: Record<string, unknown> | null }).source_metadata ?? null,
  }));
}

export async function uploadSource(projectId: string, file: File): Promise<ProjectSource> {
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch(`/api/v1/projects/${projectId}/sources/upload`, {
    method: "POST",
    body: formData,
    credentials: "include",
    headers: { "X-CSRF-Token": csrfToken() },
  });
  if (!response.ok) {
    let message = `Upload failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") message = body.detail;
    } catch {
      /* non-JSON */
    }
    throw new ApiError(response.status, "UPLOAD_FAILED", message);
  }
  const row = (await response.json()) as SourceApiRow;
  return {
    id: row.id,
    raw_text: row.raw_text ?? row.raw_content ?? "",
    created_at: row.created_at ?? row.received_at,
    source_metadata: row.source_metadata ?? null,
  };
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
  useAi: boolean = true,
  redactions?: { start: number; end: number }[],
): Promise<AnalysisRun> {
  return request<AnalysisRun>(`/projects/${projectId}/analysis`, {
    method: "POST",
    body: JSON.stringify({ source_id: sourceId, use_ai: useAi, redactions: redactions ?? null }),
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
  sections?: BriefSection[];
  validation?: BriefValidation | null;
  completeness_score?: number | null;
  generation_meta?: Record<string, unknown>;
  readiness_score: number | null;
  readiness_breakdown?: {
    weights: Record<string, number>;
    dimensions: Record<string, number>;
    deductions: string[];
    score: number;
  } | null;
  status: string;
  parent_brief_id: string | null;
  stale?: boolean;
  is_stale?: boolean;
  requirements_changed_at?: string | null;
}

export type BriefProvenance =
  | "verified_fact"
  | "client_statement"
  | "assumption"
  | "suggestion"
  | "finding";

export interface BriefEvidenceRef {
  evidence_id: string | null;
  source_id: string;
  source_label: string | null;
  quote: string;
  char_start: number | null;
  char_end: number | null;
  verification_status: EvidenceStatus;
  match_kind: MatchKind;
  page: string | null;
  section: string | null;
}

export interface BriefItem {
  text: string;
  provenance: BriefProvenance;
  requires_review: boolean;
  evidence: BriefEvidenceRef[];
  requirement_id: string | null;
  finding_id: string | null;
  notes: string | null;
}

export interface BriefSection {
  key: string;
  title: string;
  items: BriefItem[];
}

export interface BriefWarning {
  id: string;
  severity: "critical" | "high" | "medium" | "low";
  label: string;
  detail: string;
  count: number;
}

export interface BriefValidationCheck extends BriefWarning {
  key: string;
  status: "pass" | "warning" | "fail";
  items: unknown[];
}

export interface BriefAcknowledgement {
  warning_id: string;
  reason: string;
  acknowledged_by: string | null;
  acknowledged_at: string;
}

export interface BriefValidation {
  completeness_score: number;
  status: "incomplete" | "needs_review" | "ready_for_review";
  complete: boolean;
  summary: string;
  coverage?: {
    confirmed_total: number;
    covered: number;
    percent: number;
    uncovered: string[];
  };
  checks: BriefValidationCheck[];
  warnings: BriefWarning[];
  acknowledgements?: BriefAcknowledgement[];
  duplicates?: { kind: string; statements: string[]; similarity: number | null }[];
  generated_with_embeddings?: boolean;
}

export type ClarificationStatus =
  | "draft"
  | "open"
  | "pending_client"
  | "answered"
  | "under_review"
  | "accepted"
  | "rejected"
  | "further_clarification"
  | "closed"
  // Legacy status still produced by the pre-C7 question editor.
  | "resolved";

export interface ClarificationQuestion {
  id: string;
  project_id?: string;
  question: string;
  priority: string;
  status: ClarificationStatus;
  finding_id: string | null;
  requirement_id?: string | null;
  source_request_id?: string | null;
  why_clarification?: string | null;
  impact_if_unanswered?: string | null;
  suggested_format?: string | null;
  response_state?: "answered" | "unknown" | null;
  reply_source_id?: string | null;
  replied_at?: string | null;
  submitted_at?: string | null;
  decided_at?: string | null;
  decision_reason?: string | null;
  impact?: ClarificationImpact | null;
  answer_options: string[];
}

export interface ClarificationEvidenceRef {
  id: string;
  source_id: string;
  source_label: string | null;
  quote: string;
  verification_status: string;
  char_start: number | null;
  char_end: number | null;
}

export interface ClarificationImpact {
  question_id: string;
  answer_excerpt: string;
  affected_requirement_ids: string[];
  affected_requirements: { id: string; statement: string; status: string; category: string }[];
  affected_dependency_ids: string[];
  affected_finding_ids: string[];
  affected_findings: { id: string; kind: string; title: string; status: string }[];
  affected_brief_sections: string[];
  brief_id: string | null;
  brief_status: string | null;
  proposed_changes: {
    section_key: string;
    text: string;
    provenance: string;
    requires_review: boolean;
  }[];
  explanations: string[];
  applied_to_brief_id?: string | null;
  requires_human_review: boolean;
}

export interface ClarificationResponseRecord {
  id: string;
  source_id: string;
  response_state: "answered" | "unknown";
  text: string | null;
  answered_by_id: string | null;
  answered_by: string | null;
  created_at: string;
}

export interface ClarificationHistoryEntry {
  id: string;
  action: string;
  actor: string | null;
  reason: string | null;
  created_at: string;
}

export interface ClarificationDetail extends ClarificationQuestion {
  requirement: {
    id: string;
    statement: string;
    status: string;
    category: string;
    version: number;
    evidence: ClarificationEvidenceRef[];
  } | null;
  finding: {
    id: string;
    kind: string;
    title: string;
    detail: string;
    priority: string;
    status: string;
    quote: string | null;
  } | null;
  source: {
    id: string;
    label: string | null;
    source: string;
    excerpt: string;
    source_metadata: Record<string, unknown> | null;
  } | null;
  responses: ClarificationResponseRecord[];
  history: ClarificationHistoryEntry[];
}

export function listClarifications(
  projectId: string,
  status?: string,
  priority?: string,
): Promise<{ items: ClarificationDetail[]; total: number; counts: Record<string, number> }> {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (priority) params.set("priority", priority);
  const qs = params.toString();
  return request(`/projects/${projectId}/clarifications${qs ? `?${qs}` : ""}`);
}

export function generateClarifications(
  projectId: string,
): Promise<{ created: number; items: ClarificationDetail[] }> {
  return request(`/projects/${projectId}/clarifications/generate`, { method: "POST" });
}

export function getClarification(questionId: string): Promise<ClarificationDetail> {
  return request(`/clarifications/${questionId}`);
}

export function updateClarification(
  questionId: string,
  patch: {
    question?: string;
    why_clarification?: string;
    impact_if_unanswered?: string;
    suggested_format?: string;
    priority?: string;
  },
): Promise<ClarificationDetail> {
  return request(`/clarifications/${questionId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

export function submitClarification(questionId: string): Promise<ClarificationDetail> {
  return request(`/clarifications/${questionId}/submit`, { method: "POST" });
}

export function respondToClarification(
  questionId: string,
  text: string,
  responseState: "answered" | "unknown" = "answered",
): Promise<ClarificationDetail> {
  return request(`/clarifications/${questionId}/responses`, {
    method: "POST",
    body: JSON.stringify({ text, response_state: responseState }),
  });
}

export function startClarificationReview(questionId: string): Promise<ClarificationDetail> {
  return request(`/clarifications/${questionId}/review`, { method: "POST" });
}

export function decideClarification(
  questionId: string,
  action: "accept" | "reject" | "request_clarification",
  reason: string,
): Promise<ClarificationDetail> {
  return request(`/clarifications/${questionId}/decision`, {
    method: "POST",
    body: JSON.stringify({ action, reason }),
  });
}

export function previewClarificationImpact(
  questionId: string,
): Promise<ClarificationImpact> {
  return request(`/clarifications/${questionId}/impact`, { method: "POST" });
}

export function applyClarificationImpact(questionId: string): Promise<{
  question_id: string;
  brief_id: string;
  brief_status: string;
  created_new_draft: boolean;
  applied_sections: string[];
  completeness_score: number | null;
}> {
  return request(`/clarifications/${questionId}/apply`, { method: "POST" });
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

export function validateBrief(briefId: string): Promise<BriefValidation> {
  return request<BriefValidation>(`/briefs/${briefId}/validate`, {
    method: "POST",
  });
}

export function acknowledgeBriefWarning(
  briefId: string,
  warningId: string,
  reason: string,
): Promise<BriefValidation> {
  return request<BriefValidation>(
    `/briefs/${briefId}/warnings/${warningId}/acknowledge`,
    {
      method: "POST",
      body: JSON.stringify({ reason }),
    },
  );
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
  kind: "ambiguity" | "gap" | "conflict" | "risk" | "quality";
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

// ---------------------------------------------------------------------------
// C8 change impact intelligence
export type ChangeType = "addition" | "modification" | "removal" | "reversion";
export type ChangeEntityType =
  | "requirement"
  | "dependency"
  | "clarification"
  | "project"
  | "brief_section";
export type ChangeImpactStatus =
  | "detected"
  | "analysed"
  | "under_review"
  | "accepted"
  | "rejected"
  | "changes_requested"
  | "applied";

export interface ChangeAffectedRequirement {
  id: string;
  statement: string;
  status: string;
  category: string;
  version: number;
  relationship: "confirmed" | "possible" | "affected" | "direct";
  method: "dependency_graph" | "embedding_similarity" | "token_overlap" | string;
  confidence: number;
  confidence_reason: string;
  direction: "downstream" | "upstream" | "indirect" | "semantic" | string;
}

export interface ChangeReport {
  version: number;
  change_id: string;
  change_summary: string;
  change_type: ChangeType;
  entity_type: ChangeEntityType;
  field_name: string | null;
  previous_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  reason: string | null;
  source_reference: { source_request_id: string } | null;
  direct_requirements: ChangeAffectedRequirement[];
  indirect_requirements: ChangeAffectedRequirement[];
  affected_requirement_ids: string[];
  affected_requirements: ChangeAffectedRequirement[];
  deliverables: ChangeAffectedRequirement[];
  dependencies: {
    id: string;
    source_requirement_id: string;
    target_requirement_id: string;
    dependency_type: string;
    status: string;
    explanation: string;
  }[];
  invalid_dependencies: { id: string; reason: string; [key: string]: unknown }[];
  cycles: { path: string[]; statements: string[] }[];
  findings: { id: string; kind: string; title: string; status: string; priority: string }[];
  brief: {
    brief_id: string | null;
    brief_status: string | null;
    affected_sections: string[];
    section_details: { key: string; title: string; items: string[] }[];
  };
  evidence: {
    evidence_id: string;
    requirement_id: string;
    quote: string;
    verification_status: string;
    source_request_id: string;
    requires_revalidation: boolean;
    warning: string | null;
  }[];
  clarification: {
    question_id: string;
    answer_excerpt: string | null;
    affected_brief_sections: string[] | null;
    proposed_changes: { section_key: string; text: string }[];
  } | null;
  scope_impact: string[];
  risk_impact: { severity: string; detail: string }[];
  estimation: {
    quantified: boolean;
    effort: number | null;
    timeline: number | null;
    cost: number | null;
    missing_data: string[];
    note: string;
  };
  approvals: string[];
  recommended_actions: string[];
  confidence: { level: "high" | "medium" | "low"; score: number; reasons: string[] };
  proposed_updates: {
    section_key: string;
    text: string;
    provenance: string;
    requires_review: boolean;
    requirement_id: string | null;
  }[];
  requires_human_review: boolean;
  semantic_method: string;
}

export interface ChangeHistoryEntry {
  id: string;
  action: string;
  actor_user_id: string | null;
  reason: string | null;
  created_at: string | null;
}

export interface ChangeDetail {
  id: string;
  project_id: string;
  change_type: ChangeType;
  entity_type: ChangeEntityType;
  entity_id: string | null;
  requirement_id: string | null;
  requirement_statement: string | null;
  clarification_id: string | null;
  field_name: string | null;
  previous_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  reason: string | null;
  source_request_id: string | null;
  author: string | null;
  author_user_id: string | null;
  detected_at: string | null;
  created_at: string | null;
  status: ChangeImpactStatus;
  impact_id: string | null;
  impact: ChangeReport | null;
  decision: { reason: string | null; decided_at: string | null; decided_by_id: string | null } | null;
  applied_to_brief_id: string | null;
  history: ChangeHistoryEntry[];
}

export interface ChangeListResponse {
  items: ChangeDetail[];
  total: number;
  counts: Record<string, number>;
}

export function listChanges(
  projectId: string,
  filters?: { changeType?: string; status?: string; entityType?: string },
): Promise<ChangeListResponse> {
  const params = new URLSearchParams();
  if (filters?.changeType) params.set("change_type", filters.changeType);
  if (filters?.status) params.set("status", filters.status);
  if (filters?.entityType) params.set("entity_type", filters.entityType);
  const qs = params.toString();
  return request<ChangeListResponse>(
    `/projects/${projectId}/changes${qs ? `?${qs}` : ""}`,
  );
}

export function getChange(changeId: string): Promise<ChangeDetail> {
  return request<ChangeDetail>(`/changes/${changeId}`);
}

export function createChange(
  projectId: string,
  payload: {
    change_type: ChangeType;
    entity_type: ChangeEntityType;
    entity_id?: string | null;
    requirement_id?: string | null;
    clarification_id?: string | null;
    field_name?: string | null;
    previous_value?: Record<string, unknown> | null;
    new_value?: Record<string, unknown> | null;
    reason?: string | null;
    source_request_id?: string | null;
  },
): Promise<ChangeDetail> {
  return request<ChangeDetail>(`/projects/${projectId}/changes`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function analyseChange(changeId: string): Promise<ChangeDetail> {
  return request<ChangeDetail>(`/changes/${changeId}/analyse`, { method: "POST" });
}

export function reviewChange(changeId: string): Promise<ChangeDetail> {
  return request<ChangeDetail>(`/changes/${changeId}/review`, { method: "POST" });
}

export function decideChange(
  changeId: string,
  action: "accept" | "reject" | "request_changes",
  reason: string,
): Promise<ChangeDetail> {
  return request<ChangeDetail>(`/changes/${changeId}/decision`, {
    method: "POST",
    body: JSON.stringify({ action, reason }),
  });
}

export function applyChangeImpact(changeId: string): Promise<{
  change_id: string;
  impact_id: string;
  brief_id: string;
  brief_status: string;
  created_new_draft: boolean;
  applied_sections: string[];
  completeness_score: number | null;
}> {
  return request(`/changes/${changeId}/apply`, { method: "POST" });
}

// ---------------------------------------------------------------------------
// C9 project risk intelligence
export type RiskSeverity = "critical" | "high" | "medium" | "low" | "unknown";
export type RiskStatus =
  | "detected"
  | "assessed"
  | "under_review"
  | "mitigation_planned"
  | "monitoring"
  | "resolved"
  | "accepted"
  | "reopened";

export interface RiskScoring {
  assessed: boolean;
  score: number | null;
  severity: RiskSeverity;
  priority: string;
  likelihood: string;
  impact: string;
  confidence: string;
  confidence_reason: string | null;
  factors: {
    likelihood: string;
    likelihood_score: number | null;
    impact: string;
    impact_score: number | null;
    formula: string;
  };
  missing_data: string[];
  note: string;
}

export interface RiskItem {
  id: string;
  project_id: string;
  source_key: string;
  source_kind: string;
  category: string;
  title: string;
  description: string;
  explanation: string;
  root_cause: string | null;
  status: RiskStatus;
  severity: RiskSeverity;
  likelihood: string;
  impact: string;
  priority: string;
  score: number | null;
  confidence: string;
  confidence_reason: string | null;
  scoring_method: string;
  scoring: RiskScoring | null;
  owner: { user_id: string | null; name: string | null };
  requirement_id: string | null;
  finding_id: string | null;
  clarification_id: string | null;
  change_id: string | null;
  brief_id: string | null;
  affected_requirements: {
    id: string;
    statement: string;
    status: string;
    category: string;
  }[];
  affected_requirement_ids: string[];
  affected_deliverables: { id: string; statement: string; status?: string }[];
  evidence_refs: {
    evidence_id: string | null;
    requirement_id: string | null;
    quote: string;
    verification_status: string;
    source_request_id: string | null;
  }[];
  sources: Record<string, string | null>;
  recommendation: {
    summary: string;
    steps: string[];
    links: { type: string; label: string; path?: string; id?: string }[];
  } | null;
  mitigation: {
    plan: string | null;
    links: { type: string; label: string; path?: string; id?: string }[];
    planned_by: string | null;
    planned_at: string | null;
  };
  decision: { reason: string | null; decided_by: string | null; decided_at: string | null };
  review_note: string | null;
  resolved_at: string | null;
  detected_at: string | null;
  last_seen_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  related_risks: {
    id: string;
    title: string;
    severity: string;
    status: string;
    relationship: "confirmed" | "possible";
    confidence: number;
    reason: string;
    method: string;
  }[];
  propagation: { requirement_id: string; statement: string; dependency_id: string | null; reason: string }[];
  escalation: string[];
  history: { id: string; action: string; actor_user_id: string | null; reason: string | null; created_at: string | null }[];
}

export interface RiskSummary {
  total: number;
  active_total: number;
  by_severity: Record<string, number>;
  by_status: Record<string, number>;
  by_category: Record<string, number>;
  trend: {
    window_days: number;
    opened_last_window: number;
    resolved_last_window: number;
    direction: "improving" | "worsening" | "stable";
    active_total: number;
    resolved_total: number;
    accepted_total: number;
  };
  priority_risk_ids: string[];
}

export interface RiskListResponse {
  items: RiskItem[];
  total: number;
  summary: RiskSummary;
}

export function listRisks(
  projectId: string,
  filters?: { category?: string; status?: string; severity?: string },
): Promise<RiskListResponse> {
  const params = new URLSearchParams();
  if (filters?.category) params.set("category", filters.category);
  if (filters?.status) params.set("status", filters.status);
  if (filters?.severity) params.set("severity", filters.severity);
  const qs = params.toString();
  return request<RiskListResponse>(
    `/projects/${projectId}/risks${qs ? `?${qs}` : ""}`,
  );
}

export function getRiskSummary(projectId: string): Promise<RiskSummary> {
  return request<RiskSummary>(`/projects/${projectId}/risks/summary`);
}

export function detectRisks(
  projectId: string,
): Promise<{ candidates: number; created: number; refreshed: number; reopened: number; accepted: number; total: number }> {
  return request(`/projects/${projectId}/risks/detect`, { method: "POST" });
}

export function getRisk(riskId: string): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}`);
}

export function assessRisk(riskId: string): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}/assess`, { method: "POST" });
}

export function reviewRisk(riskId: string, note: string): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}/review`, {
    method: "POST",
    body: JSON.stringify({ note: note || null }),
  });
}

export function planRiskMitigation(
  riskId: string,
  plan: string,
  links: { type: string; label: string; path?: string; id?: string }[],
): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}/mitigation`, {
    method: "POST",
    body: JSON.stringify({ plan, links }),
  });
}

export function monitorRisk(riskId: string): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}/monitor`, { method: "POST" });
}

export function resolveRisk(riskId: string, reason: string): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}/resolve`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function acceptRisk(riskId: string, reason: string): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}/accept`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function reopenRisk(riskId: string, reason: string): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}/reopen`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function assignRiskOwner(
  riskId: string,
  ownerUserId: string | null,
): Promise<RiskItem> {
  return request<RiskItem>(`/risks/${riskId}/owner`, {
    method: "PATCH",
    body: JSON.stringify({ owner_user_id: ownerUserId }),
  });
}

// ---------------------------------------------------------------------------
// C10 project monitoring and health management
export type HealthStatus = "healthy" | "attention_required" | "critical";

export interface HealthDimension {
  key: string;
  label: string;
  score: number | null;
  status: string;
  weight: number;
  reasons: string[];
  data_available: boolean;
}

export interface HealthSnapshot {
  id: string;
  project_id: string;
  overall_status: HealthStatus;
  score: number | null;
  dimensions: HealthDimension[];
  reasons: string[];
  alert_count: number;
  evaluated_at: string;
  evaluated_by: { user_id: string | null; name: string | null };
  trigger: string;
  data_freshness: string;
  fingerprint: string | null;
  source_summary: Record<string, unknown>;
  recommended_actions: string[];
  created_at: string;
}

export interface MonitoringAlert {
  id: string;
  project_id: string;
  alert_key: string;
  alert_type: string;
  title: string;
  description: string;
  severity: string;
  status: string;
  reason: string;
  recommended_action: string;
  related_refs: { type: string; id?: string; title?: string }[];
  created_at: string;
  updated_at: string;
  last_seen_at: string | null;
  acknowledged_by: { user_id: string | null; name: string | null };
  acknowledged_at: string | null;
  resolved_by: { user_id: string | null; name: string | null };
  resolved_at: string | null;
  resolution_reason: string | null;
  reopened_at: string | null;
}

export interface MonitoringOverview {
  snapshot: HealthSnapshot | null;
  alerts: MonitoringAlert[];
  active_alert_count: number;
  history: HealthSnapshot[];
  trend: { evaluated_at: string; score: number | null; status: HealthStatus; alert_count: number }[];
  activity: {
    id: string;
    action: string;
    entity_type: string;
    entity_id: string;
    actor_user_id: string | null;
    actor_name: string | null;
    reason: string | null;
    created_at: string;
  }[];
}

export function getMonitoring(projectId: string): Promise<MonitoringOverview> {
  return request<MonitoringOverview>(`/projects/${projectId}/monitoring`);
}

export interface ProjectReport {
  project_id: string;
  project_name?: string;
  generated_at: string;
  reporting_period?: { from: string | null; to: string | null };
  audience?: string;
  report_type?: string;
  executive_summary?: Record<string, unknown>;
  requirement_analytics?: Record<string, unknown>;
  risk_analytics?: Record<string, unknown>;
  change_analytics?: Record<string, unknown>;
  clarification_analytics?: Record<string, unknown>;
  approval_analytics?: Record<string, unknown>;
  health_analytics?: Record<string, unknown>;
  evidence_traceability?: unknown[];
}

export function getProjectReport(
  projectId: string,
  params?: {
    audience?: string;
    reportType?: string;
    dateFrom?: string;
    dateTo?: string;
    category?: string;
    status?: string;
  },
): Promise<ProjectReport> {
  const query = new URLSearchParams();
  if (params?.audience) query.set("audience", params.audience);
  if (params?.reportType) query.set("report_type", params.reportType);
  if (params?.dateFrom) query.set("date_from", params.dateFrom);
  if (params?.dateTo) query.set("date_to", params.dateTo);
  if (params?.category) query.set("category", params.category);
  if (params?.status) query.set("status", params.status);
  const qs = query.toString();
  return request<ProjectReport>(`/projects/${projectId}/reports${qs ? `?${qs}` : ""}`);
}

export function exportProjectReportUrl(
  projectId: string,
  format: "csv" | "pdf" | "xlsx",
  reportType = "executive",
): string {
  return `/api/v1/projects/${projectId}/reports/export?format=${format}&report_type=${reportType}`;
}

export function evaluateMonitoring(
  projectId: string,
  trigger = "manual",
): Promise<MonitoringOverview> {
  return request<MonitoringOverview>(`/projects/${projectId}/monitoring/evaluate`, {
    method: "POST",
    body: JSON.stringify({ trigger }),
  });
}

export function getMonitoringHistory(projectId: string): Promise<{ items: HealthSnapshot[] }> {
  return request<{ items: HealthSnapshot[] }>(`/projects/${projectId}/monitoring/history`);
}

export function listMonitoringAlerts(projectId: string): Promise<{ items: MonitoringAlert[] }> {
  return request<{ items: MonitoringAlert[] }>(`/projects/${projectId}/monitoring/alerts`);
}

export function acknowledgeMonitoringAlert(alertId: string): Promise<MonitoringAlert> {
  return request<MonitoringAlert>(`/monitoring/alerts/${alertId}/acknowledge`, {
    method: "POST",
  });
}

export function resolveMonitoringAlert(alertId: string, reason: string): Promise<MonitoringAlert> {
  return request<MonitoringAlert>(`/monitoring/alerts/${alertId}/resolve`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export function reopenMonitoringAlert(alertId: string, reason: string): Promise<MonitoringAlert> {
  return request<MonitoringAlert>(`/monitoring/alerts/${alertId}/reopen`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}
