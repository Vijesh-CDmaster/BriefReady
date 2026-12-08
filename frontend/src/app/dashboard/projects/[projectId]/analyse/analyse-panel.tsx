"use client";

import { ArrowLeft, ArrowRight, Loader2, Play, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  listAnalyses,
  listSources,
  runAnalysis,
  type AnalysisRun,
  type ProjectSource,
} from "@/lib/analysis";
import { api } from "@/lib/api";

interface Loaded {
  sources: ProjectSource[];
  runs: AnalysisRun[];
}

export default function AnalysePanel({ projectId }: { projectId: string }) {
  const router = useRouter();
  const [sources, setSources] = useState<ProjectSource[]>([]);
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [sourceId, setSourceId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [useAi, setUseAi] = useState(true);
  const [pii, setPii] = useState<{ type: string; value: string; start: number; end: number }[]>([]);
  const [selectedPii, setSelectedPii] = useState<Set<number>>(new Set());
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchAll = useCallback(async (): Promise<Loaded> => {
    const [sourceList, analysisList] = await Promise.all([
      listSources(projectId),
      listAnalyses(projectId),
    ]);
    return { sources: sourceList, runs: analysisList.items };
  }, [projectId]);

  useEffect(() => {
    let cancelled = false;

    fetchAll()
      .then((loaded) => {
        if (cancelled) return;
        setSources(loaded.sources);
        setRuns(loaded.runs);
        setSourceId((current) => current || (loaded.sources[0]?.id ?? ""));
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "Could not load data");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [fetchAll]);

  useEffect(() => {
    if (!sourceId) return;
    const src = sources.find((s) => s.id === sourceId);
    if (!src?.raw_text) return;
    api
      .detectPii(projectId, src.raw_text)
      .then((r) => {
        setPii(r.items);
        setSelectedPii(new Set(r.items.map((_, i) => i)));
        setConfirmed(false);
      })
      .catch(() => setPii([]));
  }, [sourceId, sources, projectId]);

  const analyse = async () => {
    if (!sourceId) return;
    setBusy(true);
    setError(null);
    try {
      const redactions = pii
        .map((p, i) => (selectedPii.has(i) ? { start: p.start, end: p.end } : null))
        .filter((x): x is { start: number; end: number } => x !== null);
      const run = await runAnalysis(projectId, sourceId, useAi, redactions);
      router.push(`/dashboard/projects/${projectId}/analysis/${run.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Analysis failed");
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <Link
          href={`/dashboard/projects/${projectId}`}
          className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          Back to project
        </Link>
        <h1 className="mt-2 font-heading text-3xl font-semibold tracking-tight">
          Analyse client request
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Extraction is evidence-locked: every requirement keeps the exact quotation it
          came from, and nothing becomes confirmed without verification.
        </p>
      </div>

      {error ? (
        <Card className="border-[var(--state-missing-border)] bg-[var(--state-missing-bg)] px-4 py-3 text-sm text-[var(--state-missing-fg)]">
          <p role="alert">{error}</p>
        </Card>
      ) : null}

      {loading ? (
        <div className="space-y-3">
          <Skeleton className="h-36 w-full rounded-xl" />
          <Skeleton className="h-32 w-full rounded-xl" />
        </div>
      ) : sources.length === 0 ? (
        <Card className="border-dashed p-6">
          <p className="text-sm text-muted-foreground">
            This project has no preserved request yet. Add the client message on the
            project page first.
          </p>
          <div className="mt-4">
            <Button
              variant="outline"
              size="sm"
              nativeButton={false}
              render={<Link href={`/dashboard/projects/${projectId}`} />}
            >
              Go to project intake
            </Button>
          </div>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Run scope extraction</CardTitle>
            <CardDescription>
              Select an immutable source record to inspect and verify candidate requirements.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="source">Source request</Label>
              <select
                id="source"
                value={sourceId}
                onChange={(event) => setSourceId(event.target.value)}
                className="h-9 w-full rounded-lg border border-input bg-background px-3 text-sm text-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              >
                {sources.map((item, index) => (
                  <option key={item.id} value={item.id}>
                    {`Source ${index + 1} · ${item.raw_text.slice(0, 60).replace(/\s+/g, " ")}${
                      item.raw_text.length > 60 ? "…" : ""
                    }`}
                  </option>
                ))}
              </select>
            </div>

            {pii.length > 0 ? (
              <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 space-y-2">
                <p className="font-semibold">Detected PII before AI processing ({pii.length})</p>
                <ul className="space-y-1">
                  {pii.map((p, i) => (
                    <li key={i} className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={selectedPii.has(i)}
                        onChange={(e) => {
                          setSelectedPii((prev) => {
                            const next = new Set(prev);
                            if (e.target.checked) next.add(i);
                            else next.delete(i);
                            return next;
                          });
                        }}
                      />
                      <span>{p.type}: {p.value}</span>
                      <span className="text-muted-foreground">(offset {p.start}-{p.end})</span>
                    </li>
                  ))}
                </ul>
                <div>
                  <p className="font-semibold">AI-bound preview</p>
                  <pre className="mt-1 max-h-32 overflow-auto rounded bg-white/60 p-2 text-[10px] text-foreground">
                    {(() => {
                      const src = sources.find((s) => s.id === sourceId)?.raw_text ?? "";
                      const spans = pii
                        .map((p, i) => (selectedPii.has(i) ? [p.start, p.end] as [number, number] : null))
                        .filter((x): x is [number, number] => x !== null);
                      let out = src;
                      for (const [s, e] of [...spans].sort((a, b) => b[0] - a[0])) {
                        out = out.slice(0, s) + "[REDACTED]" + out.slice(e);
                      }
                      return out.slice(0, 400);
                    })()}
                  </pre>
                </div>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
                  I confirm the redaction choices above
                </label>
              </div>
            ) : null}

            {busy ? (
              <div className="flex items-center gap-3 rounded-lg border border-border bg-muted/40 px-3 py-2.5 text-xs text-muted-foreground">
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                <span>
                  Extracting candidate requirements → Verifying exact quotes → Checking ambiguities…
                </span>
              </div>
            ) : null}

            <label className="flex items-center gap-2 text-xs text-muted-foreground">
              <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />
              Use AI extraction (falls back to rule-only if unavailable)
            </label>

            <Button
              type="button"
              onClick={() => void analyse()}
              disabled={busy || !sourceId || (pii.length > 0 && !confirmed)}
            >
              <Play className="size-3.5" aria-hidden="true" />
              {busy ? "Analysing…" : "Run analysis"}
            </Button>
          </CardContent>
        </Card>
      )}

      <section aria-label="Previous analyses" className="space-y-3">
        <h2 className="font-heading text-lg font-semibold">Previous analyses</h2>
        {runs.length === 0 ? (
          <Card className="p-5 text-sm text-muted-foreground">No analyses yet.</Card>
        ) : (
          <Card className="divide-y divide-border overflow-hidden py-0">
            {runs.map((run) => (
              <Link
                key={run.id}
                href={`/dashboard/projects/${projectId}/analysis/${run.id}`}
                className="group flex flex-wrap items-center justify-between gap-2 px-4 py-3.5 text-sm transition-colors hover:bg-muted/50"
              >
                <div className="flex items-center gap-2.5">
                  <ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />
                  <span className="font-medium">
                    {run.requirement_count} requirement
                    {run.requirement_count === 1 ? "" : "s"}
                  </span>
                  <Badge variant="secondary">{run.engine}</Badge>
                  {!run.ai_available ? (
                    <Badge variant="outline">rule-only</Badge>
                  ) : null}
                </div>
                <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
                  {new Date(run.created_at).toLocaleString()}
                  <ArrowRight
                    className="size-3.5 transition-transform group-hover:translate-x-0.5"
                    aria-hidden="true"
                  />
                </span>
              </Link>
            ))}
          </Card>
        )}
      </section>
    </div>
  );
}
