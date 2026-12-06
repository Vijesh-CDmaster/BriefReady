export type DependencyType = "blocks" | "depends_on" | "related_to" | "prerequisite";
export type DependencyStatus = "suggested" | "active" | "completed" | "rejected";

export interface Dependency {
  id: string;
  project_id: string;
  source_requirement_id: string;
  target_requirement_id: string;
  dependency_type: DependencyType;
  status: DependencyStatus;
  explanation: string;
  is_system_suggested: boolean;
  source_request_id: string | null;
  created_by_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface DependencyList {
  items: Dependency[];
  total: number;
  counts: Record<string, number>;
}

export interface DependencyGraph {
  nodes: string[];
  edges: { id: string; source: string; target: string; type: string; status: string }[];
  total: number;
  active: number;
  suggested: number;
  completed: number;
  rejected: number;
  blocked_requirements: string[];
  circular_dependency_count: number;
  incomplete_prerequisites: number;
}

const CSRF_COOKIE = "briefready_csrf";
const CSRF_HEADER = "x-csrf-token";
function csrfToken(): string {
  const match = document.cookie.match(new RegExp(`(?:^|; )${CSRF_COOKIE}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : "";
}
async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = init?.method ?? "GET";
  const headers = new Headers(init?.headers);
  headers.set("Accept", "application/json");
  if (init?.body) headers.set("Content-Type", "application/json");
  if (method !== "GET") headers.set(CSRF_HEADER, csrfToken());
  const response = await fetch(`/api/v1${path}`, { ...init, method, headers, credentials: "include" });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") message = body.detail;
    } catch {}
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function listDependencies(projectId: string, status?: string, type?: string, requirementId?: string): Promise<DependencyList> {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (type) params.set("type", type);
  if (requirementId) params.set("requirement_id", requirementId);
  const qs = params.toString();
  return request<DependencyList>(`/projects/${projectId}/dependencies${qs ? `?${qs}` : ""}`);
}

export function createDependency(projectId: string, payload: {
  source_requirement_id: string;
  target_requirement_id: string;
  dependency_type: DependencyType;
  explanation: string;
  source_request_id?: string | null;
}): Promise<Dependency> {
  return request<Dependency>(`/projects/${projectId}/dependencies`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getDependency(id: string): Promise<Dependency> {
  return request<Dependency>(`/dependencies/${id}`);
}

export function updateDependency(id: string, patch: { dependency_type?: DependencyType; explanation?: string; status?: DependencyStatus }): Promise<Dependency> {
  return request<Dependency>(`/dependencies/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export function approveDependency(id: string): Promise<Dependency> {
  return request<Dependency>(`/dependencies/${id}/approve`, { method: "POST" });
}

export function rejectDependency(id: string, reason?: string): Promise<Dependency> {
  return request<Dependency>(`/dependencies/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
}

export function completeDependency(id: string): Promise<Dependency> {
  return request<Dependency>(`/dependencies/${id}/complete`, { method: "POST" });
}

export function deleteDependency(id: string): Promise<void> {
  return request<void>(`/dependencies/${id}`, { method: "DELETE" });
}

export function getDependencyGraph(projectId: string): Promise<DependencyGraph> {
  return request<DependencyGraph>(`/projects/${projectId}/dependencies/graph`);
}

export function detectDependencies(projectId: string): Promise<{ created: number; ids: string[] }> {
  return request<{ created: number; ids: string[] }>(`/projects/${projectId}/dependencies/detect`, { method: "POST" });
}

export function getCycles(projectId: string): Promise<{ cycles: string[][]; count: number }> {
  return request<{ cycles: string[][]; count: number }>(`/projects/${projectId}/dependencies/cycles`);
}

export function getBlocked(projectId: string): Promise<{ blocked_requirements: string[] }> {
  return request<{ blocked_requirements: string[] }>(`/projects/${projectId}/dependencies/blocked`);
}

export function getUpstream(projectId: string, requirementId: string): Promise<{ upstream: string[] }> {
  return request<{ upstream: string[] }>(`/projects/${projectId}/dependencies/upstream/${requirementId}`);
}

export function getDownstream(projectId: string, requirementId: string): Promise<{ downstream: string[] }> {
  return request<{ downstream: string[] }>(`/projects/${projectId}/dependencies/downstream/${requirementId}`);
}