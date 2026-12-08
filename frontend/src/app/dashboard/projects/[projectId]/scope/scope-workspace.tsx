"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Search } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import * as scopeApi from "@/lib/scope";
import type { ScopeFinding } from "@/lib/scope";

export default function ScopeWorkspace({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<ScopeFinding[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("all");
  const [status, setStatus] = useState("all");
  const [acting, setActing] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await scopeApi.listScope(projectId, {
        kind: kind === "all" ? undefined : kind,
        status: status === "all" ? undefined : status,
      });
      setItems(res.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load scope findings.");
    } finally {
      setLoading(false);
    }
  }, [projectId, kind, status]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await scopeApi.listScope(projectId, {
          kind: kind === "all" ? undefined : kind,
          status: status === "all" ? undefined : status,
        });
        if (!cancelled) setItems(res.items);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "Failed to load scope findings.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId, kind, status]);

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return items;
    return items.filter(
      (f) =>
        f.title.toLowerCase().includes(needle) ||
        f.detail.toLowerCase().includes(needle) ||
        (f.quote ?? "").toLowerCase().includes(needle),
    );
  }, [items, q]);

  async function detect() {
    setActing("detect");
    try {
      await scopeApi.detectScope(projectId);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Detection failed.");
    } finally {
      setActing(null);
    }
  }

  async function act(id: string, fn: () => Promise<ScopeFinding>) {
    setActing(id);
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action failed.");
    } finally {
      setActing(null);
    }
  }

  if (loading) return <p className="text-sm text-muted-foreground">Loading…</p>;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <Link href={`/dashboard/projects/${projectId}`} className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="size-3.5" /> Back
        </Link>
        <Button size="sm" onClick={() => void detect()} disabled={acting === "detect"}>
          {acting === "detect" ? "Detecting…" : "Run detection"}
        </Button>
      </div>
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
      <div className="flex flex-wrap gap-2">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="absolute left-2 top-2.5 size-4 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search findings…" className="pl-8" />
        </div>
        <select value={kind} onChange={(e) => setKind(e.target.value)} className="h-9 rounded-lg border border-input bg-background px-2 text-sm">
          <option value="all">All kinds</option>
          <option value="ambiguity">Ambiguity</option>
          <option value="gap">Gap</option>
          <option value="conflict">Conflict</option>
        </select>
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="h-9 rounded-lg border border-input bg-background px-2 text-sm">
          <option value="all">All statuses</option>
          <option value="open">Open</option>
          <option value="under_review">Under review</option>
          <option value="resolved">Resolved</option>
          <option value="dismissed">Dismissed</option>
        </select>
      </div>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Scope findings ({filtered.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {filtered.length === 0 ? (
            <p className="text-sm text-muted-foreground">No findings. Run detection.</p>
          ) : (
            <ul className="space-y-3">
              {filtered.map((f) => (
                <li key={f.id} className="rounded-lg border border-border p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline">{f.kind}</Badge>
                    <Badge variant="secondary">{f.status}</Badge>
                    {f.severity ? <Badge variant="outline">{f.severity}</Badge> : null}
                    {f.importance ? <Badge variant="outline">{f.importance}</Badge> : null}
                  </div>
                  <p className="mt-1 font-medium">{f.title}</p>
                  <p className="text-xs text-muted-foreground">{f.detail}</p>
                  {f.kind === "gap" && typeof f.extra?.question === "string" ? (
                    <p className="mt-1 text-xs font-medium">
                      Ask: {f.extra.question}
                    </p>
                  ) : null}
                  {f.quote ? <p className="mt-1 text-xs italic">“{f.quote}”</p> : null}
                  <div className="mt-2 flex flex-wrap gap-2">
                    {f.status === "open" ? (
                      <Button size="xs" variant="outline" disabled={acting === f.id} onClick={() => void act(f.id, () => scopeApi.reviewFinding(f.id))}>
                        Review
                      </Button>
                    ) : null}
                    {f.status !== "resolved" && f.status !== "dismissed" ? (
                      <>
                        <Button size="xs" variant="outline" disabled={acting === f.id} onClick={() => void act(f.id, () => scopeApi.resolveFinding(f.id, "resolved", "Resolved via scope review"))}>
                          Resolve
                        </Button>
                        <Button size="xs" variant="destructive" disabled={acting === f.id} onClick={() => void act(f.id, () => scopeApi.resolveFinding(f.id, "dismissed", "Dismissed via scope review"))}>
                          Dismiss
                        </Button>
                      </>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
