import { apiRequest } from "./api";

export interface ScopeFinding {
  id: string;
  project_id: string;
  kind: string;
  priority: string;
  severity?: string | null;
  title: string;
  detail: string;
  quote?: string | null;
  char_start?: number | null;
  char_end?: number | null;
  status: string;
  ambiguity_category?: string | null;
  importance?: string | null;
  conflict_category?: string | null;
  resolution_reason?: string | null;
  requirement_id?: string | null;
  related_requirement_id?: string | null;
  extra?: Record<string, unknown> | null;
}

export interface FindingList {
  items: ScopeFinding[];
  total: number;
  counts: Record<string, number>;
}

export async function detectScope(projectId: string): Promise<FindingList> {
  return apiRequest<FindingList>(`/projects/${projectId}/scope/detect`, { method: "POST" });
}

export async function listScope(
  projectId: string,
  params: Record<string, string | undefined> = {},
): Promise<FindingList> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) qs.set(k, v);
  const q = qs.toString();
  return apiRequest<FindingList>(`/projects/${projectId}/scope${q ? `?${q}` : ""}`);
}

export async function reviewFinding(id: string): Promise<ScopeFinding> {
  return apiRequest<ScopeFinding>(`/scope-findings/${id}/review`, { method: "POST" });
}

export async function resolveFinding(
  id: string,
  status: "resolved" | "dismissed" | "not_applicable",
  reason: string,
): Promise<ScopeFinding> {
  return apiRequest<ScopeFinding>(`/scope-findings/${id}/resolve`, {
    method: "POST",
    body: { status, reason },
  });
}

export async function updateFindingImportance(id: string, importance: string): Promise<ScopeFinding> {
  return apiRequest<ScopeFinding>(`/scope-findings/${id}/importance`, {
    method: "PATCH",
    body: { importance },
  });
}
