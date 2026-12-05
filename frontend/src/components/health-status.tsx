"use client";

import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  fetchApiHealth,
  getApiBaseUrl,
  type HealthCheckResponse,
} from "@/lib/api";

type HealthState =
  | { kind: "loading" }
  | { kind: "loaded"; data: HealthCheckResponse }
  | { kind: "error"; message: string };

export function HealthStatus() {
  const [state, setState] = useState<HealthState>({ kind: "loading" });
  const [refreshToken, setRefreshToken] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    fetchApiHealth(controller.signal)
      .then((data) => {
        setState({ kind: "loaded", data });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setState({
          kind: "error",
          message:
            err instanceof Error ? err.message : "Unable to reach backend API.",
        });
      });

    return () => controller.abort();
  }, [refreshToken]);

  const handleRefresh = () => {
    setState({ kind: "loading" });
    setRefreshToken((prev) => prev + 1);
  };

  return (
    <section
      aria-label="Backend connectivity status"
      className="rounded-xl border border-border bg-card p-6 text-card-foreground shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold">API & Database Health</h2>
          <p className="text-sm text-muted-foreground">
            Endpoint: <code>{getApiBaseUrl()}/api/v1/health</code>
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={handleRefresh}
          disabled={state.kind === "loading"}
        >
          <RefreshCw
            className={state.kind === "loading" ? "animate-spin" : undefined}
          />
          Check again
        </Button>
      </div>

      <div className="mt-4 border-t border-border pt-4 text-sm">
        {state.kind === "loading" && (
          <p className="text-muted-foreground">Checking FastAPI backend...</p>
        )}

        {state.kind === "error" && (
          <p className="text-destructive">
            Backend unreachable ({state.message}). Start FastAPI to verify live
            health.
          </p>
        )}

        {state.kind === "loaded" && (
          <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">
                Service Status
              </dt>
              <dd className="font-medium">
                {state.data.status} ({state.data.service} v{state.data.version})
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide text-muted-foreground">
                PostgreSQL
              </dt>
              <dd className="font-medium">
                {state.data.database.status}
                {state.data.database.latency_ms !== null
                  ? ` (${state.data.database.latency_ms} ms)`
                  : ""}
              </dd>
            </div>
          </dl>
        )}
      </div>
    </section>
  );
}
