"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, type ReadinessHistoryItem } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const DIMENSION_LABELS: Record<string, string> = {
  requirement_coverage: "Requirement coverage",
  evidence_verification: "Evidence verification",
  ambiguity_resolution: "Ambiguity resolution",
  conflict_resolution: "Conflict resolution",
  dependency_completion: "Dependency completion",
  clarification_progress: "Clarification progress",
  approval_progress: "Approval progress",
  critical_blockers: "Critical blockers",
};

function eventLabel(trigger: string): string {
  return trigger.replaceAll("_", " ");
}

function dimensions(item: ReadinessHistoryItem) {
  const previous = item.previous_breakdown?.dimensions ?? {};
  const next = item.new_breakdown?.dimensions ?? {};
  const keys = new Set([...Object.keys(previous), ...Object.keys(next)]);
  return [...keys].sort().map((key) => ({
    key,
    label: DIMENSION_LABELS[key] ?? eventLabel(key),
    previous: previous[key],
    next: next[key],
  }));
}

function scoreChange(item: ReadinessHistoryItem): string {
  if (item.previous_score === null) return "Initial snapshot";
  const change = item.new_score - item.previous_score;
  return `${change > 0 ? "+" : ""}${change} points`;
}

export default function ReadinessHistoryPanel({
  projectId,
}: {
  projectId: string;
}) {
  const { session } = useAuth();
  const [items, setItems] = useState<ReadinessHistoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    if (!session) return;
    let active = true;
    api
      .getReadinessHistory(projectId)
      .then((response) => {
        if (active) setItems(response.items);
      })
      .catch((cause: unknown) => {
        if (!active) return;
        setError(
          cause instanceof ApiError
            ? cause.message
            : "Unable to load readiness history.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [projectId, reloadToken, session]);

  if (loading) {
    return (
      <div className="space-y-4" role="status" aria-label="Loading readiness history">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-40 w-full rounded-xl" />
        <Skeleton className="h-40 w-full rounded-xl" />
      </div>
    );
  }

  return (
    <section className="space-y-5">
      <div>
        <Link
          href={`/dashboard/projects/${projectId}`}
          className="text-sm text-muted-foreground underline underline-offset-4 hover:text-foreground"
        >
          Back to project
        </Link>
        <h1 className="mt-2 font-heading text-3xl font-semibold tracking-tight">
          Readiness history
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Immutable readiness snapshots recorded as project decisions change.
        </p>
      </div>

      {error ? (
        <Card>
          <CardContent className="space-y-3 p-5">
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => {
                setLoading(true);
                setError(null);
                setReloadToken((token) => token + 1);
              }}
            >
              Try again
            </Button>
          </CardContent>
        </Card>
      ) : items.length === 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">No history yet</CardTitle>
            <CardDescription>
              Readiness history appears after a brief is generated or a scope
              change is accepted.
            </CardDescription>
          </CardHeader>
        </Card>
      ) : (
        <ol className="space-y-4">
          {items.map((item) => {
            const change = scoreChange(item);
            const dimensionsChanged = dimensions(item);
            return (
              <li key={item.id}>
                <Card>
                  <CardHeader className="space-y-1">
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <CardTitle className="text-base capitalize">
                        {eventLabel(item.trigger)}
                      </CardTitle>
                      <time
                        className="text-xs text-muted-foreground"
                        dateTime={item.recorded_at ?? undefined}
                      >
                        {item.recorded_at
                          ? new Date(item.recorded_at).toLocaleString()
                          : "Time unavailable"}
                      </time>
                    </div>
                    <CardDescription>
                      {item.previous_score === null
                        ? "Initial score"
                        : `Previous score: ${item.previous_score}`}
                      {" · "}
                      New score: {item.new_score}
                      {" · "}
                      {change}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <div className="flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground">
                      <span>
                        Brief:{" "}
                        {item.brief_id
                          ? item.brief_version_number !== null
                            ? `Version ${item.brief_version_number}`
                            : item.brief_id.slice(0, 8)
                          : "Not linked"}
                      </span>
                      <span>
                        Actor: {item.actor_display_name ?? (item.system_generated ? "System" : "Unavailable")}
                      </span>
                      {item.scope_change_id ? (
                        <span>Scope change: {item.scope_change_id.slice(0, 8)}</span>
                      ) : null}
                    </div>
                    {dimensionsChanged.length > 0 ? (
                      <div>
                        <h2 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                          Dimension changes
                        </h2>
                        <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
                          {dimensionsChanged.map((dimension) => (
                            <li key={dimension.key}>
                              {dimension.label}:{" "}
                              {dimension.previous === undefined
                                ? "—"
                                : `${Math.round(dimension.previous * 100)}%`}
                              {" → "}
                              {dimension.next === undefined
                                ? "—"
                                : `${Math.round(dimension.next * 100)}%`}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : null}
                    {item.explanation ? (
                      <p className="text-muted-foreground">{item.explanation}</p>
                    ) : null}
                  </CardContent>
                </Card>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
