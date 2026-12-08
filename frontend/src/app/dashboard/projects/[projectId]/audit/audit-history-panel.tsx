"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, type AuditEventItem } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function AuditHistoryPanel({ projectId }: { projectId: string }) {
  const { session } = useAuth();
  const [items, setItems] = useState<AuditEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!session) return;
    let active = true;
    api
      .getAuditEvents(projectId)
      .then((response) => {
        if (active) setItems(response.items);
      })
      .catch((cause: unknown) => {
        if (!active) return;
        setError(cause instanceof ApiError ? cause.message : "Unable to load audit history.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [projectId, session]);

  if (loading) {
    return (
      <div className="space-y-4" aria-label="Loading audit history">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-40 w-full rounded-xl" />
      </div>
    );
  }

  return (
    <section className="space-y-5">
      <div>
        <Link href={`/dashboard/projects/${projectId}`} className="text-sm text-muted-foreground underline underline-offset-4 hover:text-foreground">
          Back to project
        </Link>
        <h1 className="mt-2 font-heading text-3xl font-semibold tracking-tight">Audit history</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Append-only record of project decisions and changes.
        </p>
      </div>

      {error ? (
        <Card>
          <CardContent className="p-5">
            <p role="alert" className="text-sm text-destructive">{error}</p>
          </CardContent>
        </Card>
      ) : items.length === 0 ? (
        <Card>
          <CardContent className="p-5 text-sm text-muted-foreground">No audit events recorded yet.</CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <Card key={item.id}>
              <CardHeader className="pb-2">
                <CardTitle className="text-base">{item.action}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-1 text-sm text-muted-foreground">
                <p>Entity: {item.entity_type} ({item.entity_id})</p>
                <p>When: {item.created_at ?? "—"}</p>
                {item.reason ? <p>Reason: {item.reason}</p> : null}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </section>
  );
}
