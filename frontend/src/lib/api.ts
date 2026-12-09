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
  file_name: string | null;
  file_size: number | null;
  file_content_type: string | null;
  file_sha256: string | null;
  received_at: string;
  created_at: string;
  deleted_at: string | null;
  source_metadata?: Record<string, unknown> | null;
}

export interface SourceListResponse {
  items: Source[];
  total: number;
}

export interface ReadinessBreakdown {
  dimensions?: Record<string, number>;
}

export interface ReadinessHistoryItem {
  id: string;
  brief_id: string | null;
  brief_version_number: number | null;
  scope_change_id: string | null;
  previous_score: number | null;
  new_score: number;
  previous_breakdown: ReadinessBreakdown | null;
  new_breakdown: ReadinessBreakdown | null;
  trigger: string;
  system_generated: boolean;
  actor_user_id: string | null;
  actor_display_name: string | null;
  recorded_at: string | null;
  explanation: string | null;
}

export interface ReadinessHistoryResponse {
  items: ReadinessHistoryItem[];
}

export interface AuditEventItem {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  actor_user_id: string | null;
  old_value: unknown;
  new_value: unknown;
  reason: string | null;
  created_at: string | null;
}

export interface AuditEventResponse {
  items: AuditEventItem[];
}

export interface ClientInvitation {
  id: string;
  project_id: string;
  recipient_email: string | null;
  status: "active" | "expired" | "revoked";
  created_at: string | null;
  expires_at: string;
  revoked_at: string | null;
}

export interface CreatedClientInvitation extends ClientInvitation {
  token: string;
}

export interface ClientPortalQuestion {
  id: string;
  question: string;
  why_clarification: string | null;
  impact_if_unanswered: string | null;
  suggested_format: string | null;
  priority: string;
  answer_options: string[];
}

export interface ClientPortalData {
  project_name: string;
  client_label: string | null;
  expires_at: string;
  brief_review: ClientPortalBriefReview | null;
  questions: ClientPortalQuestion[];
}

export interface ClientPortalBriefReview {
  brief_id: string;
  title: string;
  sections: { title: string; items: string[] }[];
  content_sha256: string;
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
  { value: "ai", label: "AI" },
  { value: "ml", label: "ML" },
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

function getApiUrl(path: string): string {
  // Browser requests use Next's same-origin rewrite so host aliases such as
  // localhost and 127.0.0.1 do not split the session cookie from the app.
  const baseUrl = typeof window === "undefined" ? getApiBaseUrl() : "";
  return `${baseUrl}/api/v1${path}`;
}

/**
 * Shown when a 5xx response carries no JSON body. The Next.js dev server
 * answers like this when the API it proxies to is not running, so the user is
 * told what to start instead of seeing a bare status code.
 */
export const API_UNREACHABLE_MESSAGE =
  "The API server did not respond. Start the backend on 127.0.0.1:8000 and try again.";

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

  const response = await fetch(getApiUrl(path), {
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
      data.detail ??
        (payload === null && response.status >= 500
          ? API_UNREACHABLE_MESSAGE
          : `Request failed with status ${response.status}.`),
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

  getReadinessHistory: (projectId: string) =>
    apiRequest<ReadinessHistoryResponse>(
      `/projects/${projectId}/readiness-history`,
    ),

  getAuditEvents: (projectId: string) =>
    apiRequest<AuditEventResponse>(`/projects/${projectId}/audit-events`),

  listClientInvitations: (projectId: string) =>
    apiRequest<{ items: ClientInvitation[] }>(
      `/projects/${projectId}/client-invitations`,
    ),

  createClientInvitation: (
    projectId: string,
    body: { recipient_email?: string | null; expires_in_days: number },
  ) =>
    apiRequest<CreatedClientInvitation>(
      `/projects/${projectId}/client-invitations`,
      { method: "POST", body },
    ),

  revokeClientInvitation: (projectId: string, invitationId: string) =>
    apiRequest<ClientInvitation>(
      `/projects/${projectId}/client-invitations/${invitationId}/revoke`,
      { method: "POST" },
    ),

  getClientPortal: (token: string) =>
    apiRequest<ClientPortalData>(`/client-portal/${encodeURIComponent(token)}`),

  submitClientPortalBriefDecision: (
    token: string,
    body: {
      brief_id: string;
      content_sha256: string;
      action: "approve" | "request_changes";
      reason: string;
    },
  ) =>
    apiRequest<{ decision: string; version_id: string; version_number: number }>(
      `/client-portal/${encodeURIComponent(token)}/brief-decision`,
      { method: "POST", body },
    ),

  respondToClientPortalQuestion: (
    token: string,
    body: {
      question_id: string;
      text: string;
      response_state: "answered" | "unknown";
    },
  ) =>
    apiRequest<{ received: boolean }>(
      `/client-portal/${encodeURIComponent(token)}/responses`,
      { method: "POST", body },
    ),

  sendClientPortalMessage: (token: string, text: string) =>
    apiRequest<{ received: boolean }>(
      `/client-portal/${encodeURIComponent(token)}/messages`,
      { method: "POST", body: { text } },
    ),

  listTemplates: () => apiRequest<{ items: { id: string; name: string; description: string | null; project_type: string; categories?: string[]; questions?: string[]; deliverables?: string[]; brief_sections?: string[] }[] }>(`/project-templates`),
  getTemplate: (id: string) => apiRequest<{ id: string; name: string; description: string | null; project_type: string; categories?: string[]; questions?: string[]; deliverables?: string[]; brief_sections?: string[] }>(`/project-templates/${id}`),
  createTemplate: (body: Record<string, unknown>) => apiRequest<{ id: string }>(`/project-templates`, { method: "POST", body }),
  updateTemplate: (id: string, body: Record<string, unknown>) => apiRequest<{ ok: boolean }>(`/project-templates/${id}`, { method: "PATCH", body }),
  deleteTemplate: (id: string) => apiRequest<{ ok: boolean }>(`/project-templates/${id}`, { method: "DELETE" }),
  createProjectFromTemplate: (body: Record<string, unknown>) => apiRequest<{ id: string }>(`/projects/from-template`, { method: "POST", body }),

  listLibrary: () => apiRequest<{ items: { id: string; statement: string; category: string; tags: string[] }[] }>(`/requirement-library`),
  createLibraryItem: (body: Record<string, unknown>) => apiRequest<{ id: string }>(`/requirement-library`, { method: "POST", body }),

  listMilestones: (projectId: string) => apiRequest<{ items: { id: string; title: string; status: string; due_date: string | null; priority: string }[] }>(`/projects/${projectId}/milestones`),
  createMilestone: (projectId: string, body: Record<string, unknown>) => apiRequest<{ id: string }>(`/projects/${projectId}/milestones`, { method: "POST", body }),

  listRisks: (projectId: string) => apiRequest<{ items: { id: string; title: string; severity: string; status: string; source: string }[] }>(`/projects/${projectId}/risks`),
  createRisk: (projectId: string, body: Record<string, unknown>) => apiRequest<{ id: string }>(`/projects/${projectId}/risks`, { method: "POST", body }),

  listAcceptance: (projectId: string) => apiRequest<{ items: { id: string; statement: string; status: string; source: string; testable: boolean }[] }>(`/projects/${projectId}/acceptance-criteria`),
  createAcceptance: (projectId: string, body: Record<string, unknown>) => apiRequest<{ id: string }>(`/projects/${projectId}/acceptance-criteria`, { method: "POST", body }),
  generateAcceptance: (projectId: string, body: Record<string, unknown>) => apiRequest<{ ids: string[]; source: string }>(`/projects/${projectId}/acceptance-criteria/generate`, { method: "POST", body }),
  generateProposal: (projectId: string, body: Record<string, unknown>) => apiRequest<{ id: string }>(`/projects/${projectId}/proposals/generate`, { method: "POST", body }),

  listProposals: (projectId: string) => apiRequest<{ items: { id: string; title: string; status: string; version: number }[] }>(`/projects/${projectId}/proposals`),
  createProposal: (projectId: string, body: Record<string, unknown>) => apiRequest<{ id: string }>(`/projects/${projectId}/proposals`, { method: "POST", body }),

  listComments: (projectId: string) => apiRequest<{ items: { id: string; body: string; entity_type: string; entity_id: string; author_id: string | null; created_at: string | null }[] }>(`/projects/${projectId}/comments`),
  createComment: (projectId: string, body: Record<string, unknown>) => apiRequest<{ id: string }>(`/projects/${projectId}/comments`, { method: "POST", body }),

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

  uploadSource: async (projectId: string, file: File, label?: string | null): Promise<Source> => {
    const formData = new FormData();
    formData.append("file", file);
    if (label) formData.append("label", label);
    const token = csrfToken ?? readCookie("briefready_csrf");
    const headers: Record<string, string> = {};
    if (token) headers["X-CSRF-Token"] = token;
    const response = await fetch(
      getApiUrl(`/projects/${projectId}/sources/upload`),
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
        data.code ?? "REQUEST_FAILED",
        data.detail ??
          (payload === null && response.status >= 500
            ? API_UNREACHABLE_MESSAGE
            : `Request failed with status ${response.status}.`),
        data.fields ?? [],
      );
    }
    return payload as Source;
  },

  detectPii: (projectId: string, text: string) =>
    apiRequest<{ items: { type: string; value: string; start: number; end: number }[]; count: number }>(
      `/projects/${projectId}/pii/detect`,
      { method: "POST", body: { text } },
    ),

  downloadSourceFileUrl: (projectId: string, sourceId: string) =>
    getApiUrl(`/projects/${projectId}/sources/${sourceId}/file`),

  deleteSourceFile: (projectId: string, sourceId: string) =>
    apiRequest<void>(`/projects/${projectId}/sources/${sourceId}/file`, { method: "DELETE" }),
};
