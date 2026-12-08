import { apiRequest } from "./api";

export interface ScopeChange {
  id: string;
  change_category: string;
  previous_value: string | null;
  new_value: string | null;
  evidence: string | null;
  confidence: number | null;
  review_status: string;
  decided_by_id: string | null;
  decided_at: string | null;
  decision_reason: string | null;
  requirement_id: string | null;
  detected_at: string;
}

export interface ScopeChangeList {
  items: ScopeChange[];
  total: number;
}

export async function detectScopeDiff(projectId: string): Promise<{ created: number }> {
  return apiRequest<{ created: number }>(`/projects/${projectId}/scope-diff/detect`, { method: "POST" });
}

export async function listScopeDiff(projectId: string, status?: string): Promise<ScopeChangeList> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return apiRequest<ScopeChangeList>(`/projects/${projectId}/scope-diff${qs}`);
}

export async function decideScopeChange(
  changeId: string,
  action: "accept" | "reject" | "review",
  reason?: string,
): Promise<{ id: string; review_status: string }> {
  return apiRequest<{ id: string; review_status: string }>(`/scope-changes/${changeId}/decide`, {
    method: "POST",
    body: { action, reason: reason ?? null },
  });
}
