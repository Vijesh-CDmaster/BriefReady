export interface DatabaseHealth {
  configured: boolean;
  status: "connected" | "unavailable" | "unconfigured";
  latency_ms: number | null;
  detail: string | null;
}

export interface HealthCheckResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  timestamp: string;
  database: DatabaseHealth;
}

export interface WorkspaceSummary {
  id: string;
  name: string;
  slug: string;
  role: string;
}

export interface User {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
}

export interface AuthResponse {
  user: User;
  workspace: WorkspaceSummary;
  csrf_token: string;
}

export interface ForgotPasswordResponse {
  reset_token: string | null;
  expires_in_minutes: number;
}

export interface Project {
  id: string;
  workspace_id: string;
  name: string;
  client_label: string | null;
  description: string | null;
  project_type: string;
  project_mode: string;
  mode_source: string;
  status: string;
  created_at: string;
  updated_at: string;
  source_count: number;
}

export interface ProjectListResponse {
  items: Project[];
  total: number;
  has_more: boolean;
}

export interface Source {
  id: string;
  workspace_id: string;
  project_id: string | null;
  source: string;
  label: string | null;
  raw_content: string;
  content_sha256: string;
  pii_redacted: boolean;
  received_at: string;
  created_at: string;
  deleted_at: string | null;
  source_metadata?: Record<string, unknown> | null;
}

export interface SourceListResponse {
  items: Source[];
  total: number;
}

export interface DetectionResult {
  project_type: string;
  project_mode: string;
  confidence: number;
  matched_signals: string[];
  runner_up: string | null;
  runner_up_score: number;
}

export const PROJECT_TYPES = [
  { value: "general", label: "General / other" },
  { value: "website", label: "Website / landing page" },
  { value: "mobile_app", label: "Mobile application" },
  { value: "saas", label: "SaaS product" },
  { value: "ecommerce", label: "E-commerce" },
  { value: "api", label: "API / integration" },
  { value: "automation", label: "Automation" },
  { value: "book", label: "Book / manuscript" },
  { value: "brand", label: "Brand / identity" },
  { value: "ai_ml", label: "AI / ML" },
] as const;

export const PROJECT_STATUS_LABELS: Record<string, string> = {
  draft: "Draft",
  analyzing: "Analysing",
  in_review: "In review",
  awaiting_client: "Awaiting client",
  approved: "Approved",
  archived: "Archived",
};

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  return configured && configured.length > 0
    ? configured.replace(/\/+$/, "")
    : "http://127.0.0.1:8000";
}

export class ApiError extends Error {
  status: number;
  code: string;
  fields: string[];

  constructor(status: number, code: string, message: string, fields: string[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  if (method !== "GET") {
    const token = csrfToken ?? readCookie("briefready_csrf");
    if (token) headers["X-CSRF-Token"] = token;
  }

  const response = await fetch(`${getApiBaseUrl()}/api/v1${path}`, {
    method,
    headers,
    credentials: "include",
    cache: "no-store",
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    signal: options.signal,
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const data = (payload ?? {}) as {
      detail?: string;
      code?: string;
      fields?: string[];
    };
    throw new ApiError(
      response.status,
      data.code ?? "REQUEST_FAILED",
      data.detail ?? `Request failed with status ${response.status}.`,
      data.fields ?? [],
    );
  }

  return payload as T;
}

export const api = {
  health: (signal?: AbortSignal) => apiRequest<HealthCheckResponse>("/health", { signal }),

  register: (body: { email: string; password: string; display_name: string }) =>
    apiRequest<AuthResponse>("/auth/register", { method: "POST", body }),

  login: (body: { email: string; password: string }) =>
    apiRequest<AuthResponse>("/auth/login", { method: "POST", body }),

  logout: () => apiRequest<void>("/auth/logout", { method: "POST" }),

  me: () => apiRequest<AuthResponse>("/auth/me"),

  forgotPassword: (body: { email: string }) =>
    apiRequest<ForgotPasswordResponse>("/auth/password/forgot", {
      method: "POST",
      body,
    }),

  resetPassword: (body: { token: string; password: string }) =>
    apiRequest<void>("/auth/password/reset", { method: "POST", body }),

  listProjects: (workspaceId: string) =>
    apiRequest<ProjectListResponse>(`/workspaces/${workspaceId}/projects`),

  createProject: (
    workspaceId: string,
    body: {
      name: string;
      client_label?: string | null;
      description?: string | null;
      project_type: string;
    },
  ) =>
    apiRequest<Project>(`/workspaces/${workspaceId}/projects`, {
      method: "POST",
      body,
    }),

  detectType: (workspaceId: string, text: string) =>
    apiRequest<DetectionResult>(`/workspaces/${workspaceId}/projects/detect-type`, {
      method: "POST",
      body: { text },
    }),

  getProject: (projectId: string) => apiRequest<Project>(`/projects/${projectId}`),

  updateProject: (
    projectId: string,
    body: Partial<{ name: string; client_label: string; description: string; project_type: string }>,
  ) => apiRequest<Project>(`/projects/${projectId}`, { method: "PATCH", body }),

  archiveProject: (projectId: string) =>
    apiRequest<Project>(`/projects/${projectId}/archive`, { method: "POST" }),

  listSources: (projectId: string) =>
    apiRequest<SourceListResponse>(`/projects/${projectId}/sources`),

  createSource: (
    projectId: string,
    body: { raw_text: string; label?: string | null; source_type?: string },
  ) =>
    apiRequest<Source>(`/projects/${projectId}/sources`, { method: "POST", body }),

  uploadSource: async (projectId: string, file: File): Promise<Source> => {
    const formData = new FormData();
    formData.append("file", file);
    const token = csrfToken ?? readCookie("briefready_csrf");
    const headers: Record<string, string> = {};
    if (token) headers["X-CSRF-Token"] = token;
    const response = await fetch(
      `${getApiBaseUrl()}/api/v1/projects/${projectId}/sources/upload`,
      {
        method: "POST",
        body: formData,
        credentials: "include",
        cache: "no-store",
        headers,
      },
    );
    const text = await response.text();
    let payload: unknown = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = null;
      }
    }
    if (!response.ok) {
      const data = (payload ?? {}) as { detail?: string; code?: string; fields?: string[] };
      throw new ApiError(
        response.status,
        data.code ?? "UPLOAD_FAILED",
        data.detail ?? `Upload failed with status ${response.status}.`,
        data.fields ?? [],
      );
    }
    return payload as Source;
  },
};
