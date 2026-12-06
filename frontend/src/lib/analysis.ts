// Typed access to the analysis API. Kept beside `api.ts` so the existing
// client stays untouched; it reuses the same cookie-based session and the
// double-submit CSRF header the backend requires for mutations.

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
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") message = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new Error(message);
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

export function getAnalysis(analysisId: string): Promise<AnalysisRun> {
  return request<AnalysisRun>(`/analysis/${analysisId}`);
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

export function reverifyRequirement(requirementId: string): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}/verify`, {
    method: "POST",
  });
}

export function updateRequirement(
  requirementId: string,
  patch: { statement?: string; status?: RequirementStatus },
): Promise<Requirement> {
  return request<Requirement>(`/requirements/${requirementId}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
}

/** The source id of a run, tolerating either field name. */
export function sourceIdOf(run: AnalysisRun): string {
  return (
    run.source_request_id ??
    (run as unknown as { source_id?: string }).source_id ??
    ""
  );
}
