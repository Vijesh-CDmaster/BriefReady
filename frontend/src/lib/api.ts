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

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  return configured && configured.length > 0
    ? configured.replace(/\/+$/, "")
    : "http://127.0.0.1:8000";
}

export async function fetchApiHealth(
  signal?: AbortSignal,
): Promise<HealthCheckResponse> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/health`, {
    method: "GET",
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal,
  });

  if (!response.ok) {
    throw new Error(`Health check failed with status ${response.status}`);
  }

  return (await response.json()) as HealthCheckResponse;
}
