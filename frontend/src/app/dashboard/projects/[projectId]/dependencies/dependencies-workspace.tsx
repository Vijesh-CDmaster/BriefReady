"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { listAnalyses, type Requirement } from "@/lib/analysis";
import * as depApi from "@/lib/dependencies";
import DependencyGraphView from "./dependency-graph";
import type { Dependency, DependencyGraph } from "@/lib/dependencies";

export default function DependenciesWorkspace({ projectId }: { projectId: string }) {
  const [requirements, setRequirements] = useState<Requirement[]>([]);
  const [deps, setDeps] = useState<Dependency[]>([]);
  const [graph, setGraph] = useState<DependencyGraph | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [sourceId, setSourceId] = useState<string>("");
  const [targetId, setTargetId] = useState<string>("");
  const [depType, setDepType] = useState<depApi.DependencyType>("depends_on");
  const [explanation, setExplanation] = useState("");
  const [creating, setCreating] = useState(false);
  const [actingId, setActingId] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const analyses = await listAnalyses(projectId);
      const first = analyses.items?.[0];
      const reqs = first?.requirements ?? [];
      setRequirements(reqs);
      const list = await depApi.listDependencies(projectId);
      setDeps(list.items);
      const g = await depApi.getDependencyGraph(projectId);
      setGraph(g);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load dependencies.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!cancelled) await load();
    })();
    return () => {
      cancelled = true;
    };
  }, [load]);

  const filtered = useMemo(() => {
    return deps.filter((d) => {
      if (statusFilter !== "all" && d.status !== statusFilter) return false;
      if (typeFilter !== "all" && d.dependency_type !== typeFilter) return false;
      return true;
    });
  }, [deps, statusFilter, typeFilter]);

  const reqMap = useMemo(() => {
    const m = new Map<string, Requirement>();
    for (const r of requirements) m.set(r.id, r);
    return m;
  }, [requirements]);

  async function handleCreate() {
    if (!sourceId || !targetId || !explanation.trim()) return;
    setCreating(true);
    setError(null);
    try {
      await depApi.createDependency(projectId, {
        source_requirement_id: sourceId,
        target_requirement_id: targetId,
        dependency_type: depType,
        explanation: explanation.trim(),
      });
      setExplanation("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to create dependency.");
    } finally {
      setCreating(false);
    }
  }

  async function handleDetect() {
    setCreating(true);
    setError(null);
    try {
      await depApi.detectDependencies(projectId);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Detection failed.");
    } finally {
      setCreating(false);
    }
  }

  async function act(id: string, fn: () => Promise<Dependency | void>) {
    setActingId(id);
    setError(null);
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action failed.");
    } finally {
      setActingId(null);
    }
  }

  if (loading) return <p className="text-sm text-muted-foreground">Loading…</p>;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Dependency overview</CardTitle>
          <CardDescription>
            Relationships between requirements. Suggestions stay suggested until approved.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-2 sm:grid-cols-4 text-sm">
          <div>Total: {graph?.total ?? 0}</div>
          <div>Active: {graph?.active ?? 0}</div>
          <div>Suggested: {graph?.suggested ?? 0}</div>
          <div>Blocked requirements: {graph?.blocked_requirements.length ?? 0}</div>
          <div>Circular dependencies: {graph?.circular_dependency_count ?? 0}</div>
          <div>Completed: {graph?.completed ?? 0}</div>
          <div>Rejected: {graph?.rejected ?? 0}</div>
          <div>Incomplete prerequisites: {graph?.incomplete_prerequisites ?? 0}</div>
        </CardContent>
      </Card>

      {error ? (
        <p className="text-sm text-[var(--state-missing-fg)]" role="alert">
          {error}
        </p>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Create dependency</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <div className="grid gap-2 sm:grid-cols-2">
            <select
              value={sourceId}
              onChange={(e) => setSourceId(e.target.value)}
              className="h-9 rounded-lg border border-input bg-background px-2 text-sm"
              aria-label="Source requirement"
            >
              <option value="">Source requirement…</option>
              {requirements.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.statement.slice(0, 60)}
                </option>
              ))}
            </select>
            <select
              value={targetId}
              onChange={(e) => setTargetId(e.target.value)}
              className="h-9 rounded-lg border border-input bg-background px-2 text-sm"
              aria-label="Target requirement"
            >
              <option value="">Target requirement…</option>
              {requirements.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.statement.slice(0, 60)}
                </option>
              ))}
            </select>
          </div>
          <div className="flex flex-wrap gap-2">
            <select
              value={depType}
              onChange={(e) => setDepType(e.target.value as depApi.DependencyType)}
              className="h-9 rounded-lg border border-input bg-background px-2 text-sm"
              aria-label="Dependency type"
            >
              <option value="blocks">blocks</option>
              <option value="depends_on">depends_on</option>
              <option value="prerequisite">prerequisite</option>
              <option value="related_to">related_to</option>
            </select>
            <Input
              value={explanation}
              onChange={(e) => setExplanation(e.target.value)}
              placeholder="Explanation…"
              className="flex-1"
            />
            <Button type="button" size="sm" disabled={creating} onClick={() => void handleCreate()}>
              Create
            </Button>
            <Button type="button" size="sm" variant="outline" disabled={creating} onClick={() => void handleDetect()}>
              Detect suggestions
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="text-base">Dependencies</CardTitle>
            <Badge variant="secondary">{filtered.length} shown</Badge>
          </div>
          <div className="flex flex-wrap gap-2">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            >
              <option value="all">All statuses</option>
              <option value="suggested">Suggested</option>
              <option value="active">Active</option>
              <option value="completed">Completed</option>
              <option value="rejected">Rejected</option>
            </select>
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="h-8 rounded-lg border border-input bg-background px-2 text-xs"
            >
              <option value="all">All types</option>
              <option value="blocks">blocks</option>
              <option value="depends_on">depends_on</option>
              <option value="prerequisite">prerequisite</option>
              <option value="related_to">related_to</option>
            </select>
          </div>
        </CardHeader>
        <CardContent>
          {filtered.length === 0 ? (
            <p className="text-sm text-muted-foreground">No dependencies match these filters.</p>
          ) : (
            <ul className="space-y-2">
              {filtered.map((d) => {
                const src = reqMap.get(d.source_requirement_id);
                const tgt = reqMap.get(d.target_requirement_id);
                return (
                  <li key={d.id} className="rounded-lg border border-border bg-card p-3 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className="text-[10px] uppercase">
                        {d.dependency_type}
                      </Badge>
                      <Badge variant="outline" className="text-[10px]">
                        {d.status}
                      </Badge>
                      {d.is_system_suggested ? (
                        <Badge variant="secondary" className="text-[10px]">
                          suggested by system
                        </Badge>
                      ) : null}
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {src?.statement?.slice(0, 80) ?? d.source_requirement_id} → {tgt?.statement?.slice(0, 80) ?? d.target_requirement_id}
                    </p>
                    <p className="mt-1 text-xs">{d.explanation}</p>
                    {d.status === "suggested" || d.status === "active" ? (
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        {d.status === "suggested" ? (
                          <Button
                            type="button"
                            size="xs"
                            variant="outline"
                            disabled={actingId === d.id}
                            onClick={() => void act(d.id, () => depApi.approveDependency(d.id))}
                          >
                            Approve
                          </Button>
                        ) : null}
                        {d.status === "active" ? (
                          <Button
                            type="button"
                            size="xs"
                            variant="outline"
                            disabled={actingId === d.id}
                            onClick={() => void act(d.id, () => depApi.completeDependency(d.id))}
                          >
                            Complete
                          </Button>
                        ) : null}
                        <Input
                          value={rejectReason}
                          onChange={(e) => setRejectReason(e.target.value)}
                          placeholder="Rejection reason…"
                          className="h-8 max-w-xs text-xs"
                        />
                        <Button
                          type="button"
                          size="xs"
                          variant="destructive"
                          disabled={actingId === d.id}
                          onClick={() =>
                            void act(d.id, () => depApi.rejectDependency(d.id, rejectReason))
                          }
                        >
                          Reject
                        </Button>
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          disabled={actingId === d.id}
                          onClick={() => void act(d.id, () => depApi.deleteDependency(d.id))}
                        >
                          Delete
                        </Button>
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Dependency graph</CardTitle>
          <CardDescription>Visual map of requirement dependencies.</CardDescription>
        </CardHeader>
        <CardContent>
          <DependencyGraphView requirements={requirements} dependencies={deps} />
        </CardContent>
      </Card>

      {graph && graph.blocked_requirements.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Blocked requirements</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="list-disc pl-5 text-sm">
              {graph.blocked_requirements.map((id: string) => (
                <li key={id}>{reqMap.get(id)?.statement?.slice(0, 80) ?? id}</li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}