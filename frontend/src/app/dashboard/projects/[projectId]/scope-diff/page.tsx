"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import { decideScopeChange, detectScopeDiff, listScopeDiff, type ScopeChange } from "@/lib/scope-diff";

export default function ScopeDiffPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const [items, setItems] = useState<ScopeChange[]>([]);
  const [loading, setLoading] = useState(false);
  const [detecting, setDetecting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await listScopeDiff(projectId);
      setItems(res.items);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load scope diff");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const handleDetect = async () => {
    setDetecting(true);
    try {
      const res = await detectScopeDiff(projectId);
      toast.success(`Detected ${res.created} changes`);
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not detect changes");
    } finally {
      setDetecting(false);
    }
  };

  const handleDecide = async (id: string, action: "accept" | "reject" | "review", reason?: string) => {
    try {
      await decideScopeChange(id, action, reason);
      toast.success(`Change ${action}ed`);
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not record decision");
    }
  };

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">Scope comparison</h1>
        <Button onClick={() => void handleDetect()} disabled={detecting}>
          {detecting ? "Detecting…" : "Detect changes"}
        </Button>
      </div>
      {loading ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
      {items.length === 0 && !loading ? (
        <p className="text-sm text-muted-foreground">No scope changes yet. Run detection after a client reply.</p>
      ) : null}
      <div className="space-y-3">
        {items.map((c) => (
          <Card key={c.id}>
            <CardHeader>
              <CardTitle className="text-base">{c.change_category}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <p className="text-xs font-semibold text-muted-foreground">Previous</p>
                  <p className="whitespace-pre-wrap">{c.previous_value ?? "—"}</p>
                </div>
                <div>
                  <p className="text-xs font-semibold text-muted-foreground">New</p>
                  <p className="whitespace-pre-wrap">{c.new_value ?? "—"}</p>
                </div>
              </div>
              {c.evidence ? <p className="text-xs text-muted-foreground">Evidence: “{c.evidence}”</p> : null}
              <p className="text-xs text-muted-foreground">
                Status: {c.review_status} · confidence {c.confidence ?? "n/a"} · {new Date(c.detected_at).toLocaleString()}
              </p>
              {c.decision_reason ? <p className="text-xs">Reason: {c.decision_reason}</p> : null}
              <div className="flex gap-2 pt-1">
                <Button size="sm" onClick={() => void handleDecide(c.id, "accept", prompt("Reason?") ?? undefined)}>
                  Accept
                </Button>
                <Button size="sm" variant="destructive" onClick={() => void handleDecide(c.id, "reject", prompt("Reason?") ?? undefined)}>
                  Reject
                </Button>
                <Button size="sm" variant="outline" onClick={() => void handleDecide(c.id, "review", prompt("Reason?") ?? undefined)}>
                  Review
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
