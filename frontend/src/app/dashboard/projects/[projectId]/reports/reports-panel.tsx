"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getProjectReport, exportProjectReportUrl, type ProjectReport } from "@/lib/analysis";

export default function ReportsPanel({ projectId }: { projectId: string }) {
  const [report, setReport] = useState<ProjectReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [audience, setAudience] = useState<"internal" | "client">("internal");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setReport(await getProjectReport(projectId, { audience }));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load report");
    } finally {
      setLoading(false);
    }
  }, [projectId, audience]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const exec = (report?.executive_summary ?? {}) as Record<string, unknown>;
  const req = (report?.requirement_analytics ?? {}) as Record<string, unknown>;
  const risk = (report?.risk_analytics ?? {}) as Record<string, unknown>;
  const changes = (report?.change_analytics ?? {}) as Record<string, unknown>;
  const health = (report?.health_analytics ?? {}) as Record<string, unknown>;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Project reports and analytics</CardTitle>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={() => setAudience(audience === "internal" ? "client" : "internal")}>
              Audience: {audience}
            </Button>
            <Button size="sm" variant="outline" onClick={() => void load()}>
              Refresh
            </Button>
            <a href={exportProjectReportUrl(projectId, "csv")} className="inline-flex">
              <Button size="sm" variant="secondary">Export CSV</Button>
            </a>
            <a href={exportProjectReportUrl(projectId, "xlsx")} className="inline-flex">
              <Button size="sm" variant="secondary">Export XLSX</Button>
            </a>
            <a href={exportProjectReportUrl(projectId, "pdf")} className="inline-flex">
              <Button size="sm" variant="secondary">Export PDF</Button>
            </a>
          </div>
        </CardHeader>
        <CardContent>
          {loading ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
          {!loading && report ? (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded border p-3">
                <div className="text-xs text-muted-foreground">Requirements</div>
                <div className="text-2xl font-semibold">{String(req.total ?? 0)}</div>
              </div>
              <div className="rounded border p-3">
                <div className="text-xs text-muted-foreground">Active risks</div>
                <div className="text-2xl font-semibold">{String(risk.active ?? 0)}</div>
              </div>
              <div className="rounded border p-3">
                <div className="text-xs text-muted-foreground">Changes</div>
                <div className="text-2xl font-semibold">{String(changes.total ?? 0)}</div>
              </div>
              <div className="rounded border p-3">
                <div className="text-xs text-muted-foreground">Health score</div>
                <div className="text-2xl font-semibold">
                  {health.current && typeof health.current === "object"
                    ? String((health.current as Record<string, unknown>).score ?? "n/a")
                    : "n/a"}
                </div>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {!loading && report ? (
        <>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Executive summary</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <pre className="whitespace-pre-wrap rounded bg-muted p-3 text-xs">
                {JSON.stringify(exec, null, 2)}
              </pre>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Requirement analytics</CardTitle>
            </CardHeader>
            <CardContent>
              <pre className="whitespace-pre-wrap rounded bg-muted p-3 text-xs">
                {JSON.stringify(req, null, 2)}
              </pre>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Risk and change analytics</CardTitle>
            </CardHeader>
            <CardContent>
              <pre className="whitespace-pre-wrap rounded bg-muted p-3 text-xs">
                {JSON.stringify({ risk, changes }, null, 2)}
              </pre>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Health analytics</CardTitle>
            </CardHeader>
            <CardContent>
              <pre className="whitespace-pre-wrap rounded bg-muted p-3 text-xs">
                {JSON.stringify(health, null, 2)}
              </pre>
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  );
}