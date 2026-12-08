"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import {
  acknowledgeMonitoringAlert,
  evaluateMonitoring,
  getMonitoring,
  resolveMonitoringAlert,
  reopenMonitoringAlert,
  type HealthSnapshot,
  type MonitoringAlert,
  type MonitoringOverview,
} from "@/lib/analysis";

const STATUS_STYLES: Record<string, string> = {
  healthy: "bg-green-100 text-green-800",
  attention_required: "bg-amber-100 text-amber-900",
  critical: "bg-red-100 text-red-800",
};

const SEVERITY_STYLES: Record<string, string> = {
  critical: "bg-red-100 text-red-800",
  high: "bg-orange-100 text-orange-900",
  medium: "bg-yellow-100 text-yellow-800",
  low: "bg-slate-100 text-slate-700",
};

const ALERT_STATUS_STYLES: Record<string, string> = {
  open: "bg-slate-100 text-slate-700",
  acknowledged: "bg-blue-100 text-blue-800",
  resolved: "bg-green-100 text-green-800",
  reopened: "bg-orange-100 text-orange-900",
};

export default function MonitoringPanel({ projectId }: { projectId: string }) {
  const [data, setData] = useState<MonitoringOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState("");
  const [selectedAlertId, setSelectedAlertId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setData(await getMonitoring(projectId));
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load monitoring");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const handleEvaluate = async () => {
    setBusy(true);
    try {
      const result = await evaluateMonitoring(projectId);
      setData(result);
      toast.success("Project health evaluated");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not evaluate health");
    } finally {
      setBusy(false);
    }
  };

  const handleAcknowledge = async (alert: MonitoringAlert) => {
    setBusy(true);
    try {
      await acknowledgeMonitoringAlert(alert.id);
      await load();
      toast.success("Alert acknowledged");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not acknowledge alert");
    } finally {
      setBusy(false);
    }
  };

  const handleResolve = async (alert: MonitoringAlert) => {
    if (reason.trim().length < 3) {
      toast.error("A resolution reason is required");
      return;
    }
    setBusy(true);
    try {
      await resolveMonitoringAlert(alert.id, reason.trim());
      setReason("");
      setSelectedAlertId(null);
      await load();
      toast.success("Alert resolved");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not resolve alert");
    } finally {
      setBusy(false);
    }
  };

  const handleReopen = async (alert: MonitoringAlert) => {
    if (reason.trim().length < 3) {
      toast.error("A reopen reason is required");
      return;
    }
    setBusy(true);
    try {
      await reopenMonitoringAlert(alert.id, reason.trim());
      setReason("");
      setSelectedAlertId(null);
      await load();
      toast.success("Alert reopened");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not reopen alert");
    } finally {
      setBusy(false);
    }
  };

  const snapshot = data?.snapshot ?? null;
  const alerts = data?.alerts ?? [];

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Project monitoring</CardTitle>
          <Button size="sm" variant="outline" onClick={() => void handleEvaluate()} disabled={busy}>
            {busy ? "Working…" : "Evaluate now"}
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          {loading ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
          {!loading && !snapshot ? (
            <p className="text-sm text-muted-foreground">
              No monitoring evaluation yet. Run “Evaluate now” to calculate project health.
            </p>
          ) : null}
          {snapshot ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full px-2 py-0.5 text-sm font-medium ${
                    STATUS_STYLES[snapshot.overall_status] ?? "bg-muted"
                  }`}
                >
                  {snapshot.overall_status.replaceAll("_", " ")}
                </span>
                <span className="text-sm text-muted-foreground">
                  Score: {snapshot.score === null ? "not available" : snapshot.score}/100
                </span>
                <span className="text-sm text-muted-foreground">
                  Alerts: {snapshot.alert_count}
                </span>
                <span className="text-sm text-muted-foreground">
                  Last evaluated: {new Date(snapshot.evaluated_at).toLocaleString()}
                </span>
                <span className="text-xs text-muted-foreground">
                  Freshness: {snapshot.data_freshness} · Trigger: {snapshot.trigger}
                </span>
              </div>

              {snapshot.reasons.length > 0 ? (
                <ul className="list-disc pl-5 text-sm text-muted-foreground">
                  {snapshot.reasons.map((reasonText, index) => (
                    <li key={index}>{reasonText}</li>
                  ))}
                </ul>
              ) : null}

              {snapshot.recommended_actions.length > 0 ? (
                <div className="rounded border p-2 text-sm">
                  <div className="font-semibold">Recommended next actions</div>
                  <ul className="mt-1 list-disc pl-5 text-muted-foreground">
                    {snapshot.recommended_actions.map((action, index) => (
                      <li key={index}>{action}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              <div className="grid gap-2 sm:grid-cols-2">
                {snapshot.dimensions.map((dimension) => (
                  <div key={dimension.key} className="rounded border p-2 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium">{dimension.label}</span>
                      <span className="text-muted-foreground">
                        {dimension.score === null ? "n/a" : `${dimension.score}/100`}
                      </span>
                    </div>
                    <div className="mt-1 text-muted-foreground">
                      {dimension.reasons.join(" ")}
                    </div>
                  </div>
                ))}
              </div>
            </>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Active alerts</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {alerts.length === 0 ? (
            <p className="text-sm text-muted-foreground">No monitoring alerts.</p>
          ) : null}
          <ul className="space-y-2">
            {alerts.map((alert) => (
              <li key={alert.id} className="rounded border p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                      SEVERITY_STYLES[alert.severity] ?? "bg-muted"
                    }`}
                  >
                    {alert.severity}
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                      ALERT_STATUS_STYLES[alert.status] ?? "bg-muted"
                    }`}
                  >
                    {alert.status}
                  </span>
                  <span className="text-[10px] text-muted-foreground">{alert.alert_type}</span>
                </div>
                <p className="mt-1 font-medium">{alert.title}</p>
                <p className="mt-1 text-xs text-muted-foreground">{alert.description}</p>
                <p className="mt-1 text-xs text-muted-foreground">{alert.reason}</p>
                <p className="mt-1 text-xs">Recommended: {alert.recommended_action}</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {alert.status === "open" || alert.status === "reopened" ? (
                    <Button size="sm" variant="outline" onClick={() => void handleAcknowledge(alert)} disabled={busy}>
                      Acknowledge
                    </Button>
                  ) : null}
                  {alert.status !== "resolved" ? (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => setSelectedAlertId(alert.id)}
                      disabled={busy}
                    >
                      Resolve
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setSelectedAlertId(alert.id)}
                      disabled={busy}
                    >
                      Reopen
                    </Button>
                  )}
                </div>
                {selectedAlertId === alert.id ? (
                  <div className="mt-2 space-y-2">
                    <Textarea
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      rows={2}
                      placeholder="Reason (min 3 characters)…"
                    />
                    <div className="flex gap-2">
                      {alert.status !== "resolved" ? (
                        <Button size="sm" onClick={() => void handleResolve(alert)} disabled={busy}>
                          Confirm resolve
                        </Button>
                      ) : (
                        <Button size="sm" onClick={() => void handleReopen(alert)} disabled={busy}>
                          Confirm reopen
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          setSelectedAlertId(null);
                          setReason("");
                        }}
                      >
                        Cancel
                      </Button>
                    </div>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Health history</CardTitle>
        </CardHeader>
        <CardContent>
          {data?.history?.length ? (
            <ul className="space-y-2 text-sm">
              {data.history.map((item: HealthSnapshot) => (
                <li key={item.id} className="rounded border p-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">
                      {item.overall_status.replaceAll("_", " ")} ({item.score === null ? "n/a" : item.score})
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {new Date(item.evaluated_at).toLocaleString()}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No history yet.</p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent activity</CardTitle>
        </CardHeader>
        <CardContent>
          {data?.activity?.length ? (
            <ul className="space-y-2 text-sm">
              {data.activity.map((item) => (
                <li key={item.id} className="rounded border p-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{item.action.replaceAll("_", " ")}</span>
                    <span className="text-xs text-muted-foreground">
                      {new Date(item.created_at).toLocaleString()}
                    </span>
                  </div>
                  <div className="text-xs text-muted-foreground">
                    {item.entity_type} · {item.actor_name ?? "system"}
                    {item.reason ? ` · ${item.reason}` : ""}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No activity recorded yet.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
