"use client";

import { useCallback, useEffect, useState } from "react";


import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type Tab = "milestones" | "risks" | "acceptance" | "proposals" | "comments";

export default function AdvancedPanel({ projectId }: { projectId: string }) {
  const { session } = useAuth();
  const [tab, setTab] = useState<Tab>("milestones");
  const [title, setTitle] = useState("");
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!session) return;
    setLoading(true);
    try {
      if (tab === "milestones") setItems((await api.listMilestones(projectId)).items);
      else if (tab === "risks") setItems((await api.listRisks(projectId)).items);
      else if (tab === "acceptance") setItems((await api.listAcceptance(projectId)).items);
      else if (tab === "proposals") setItems((await api.listProposals(projectId)).items);
      else setItems((await api.listComments(projectId)).items);
    } finally {
      setLoading(false);
    }
  }, [projectId, session, tab]);

  useEffect(() => { void (async () => { await load(); })(); }, [load]);

  const create = async () => {
    if (!title.trim()) return;
    if (tab === "milestones") await api.createMilestone(projectId, { title });
    else if (tab === "risks") await api.createRisk(projectId, { title });
    else if (tab === "acceptance") await api.createAcceptance(projectId, { statement: title });
    else if (tab === "proposals") await api.createProposal(projectId, { title });
    else await api.createComment(projectId, { body: title });
    setTitle("");
    await load();
  };

  return (
    <section className="space-y-4">
      <h1 className="font-heading text-3xl font-semibold">Advanced features</h1>
      <div className="flex gap-2 flex-wrap">
        {(["milestones", "risks", "acceptance", "proposals", "comments"] as Tab[]).map((t) => (
          <Button key={t} variant={tab === t ? "default" : "outline"} onClick={() => setTab(t)}>
            {t}
          </Button>
        ))}
      </div>
      <div className="flex gap-2">
        <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder={`New ${tab} title`} />
        <Button onClick={create}>Create</Button>
        {tab === "acceptance" && <Button variant="outline" onClick={async () => { await api.generateAcceptance(projectId, {}); await load(); }}>Generate</Button>}
        {tab === "proposals" && <Button variant="outline" onClick={async () => { await api.generateProposal(projectId, { title }); await load(); }}>Generate</Button>}
      </div>
      {loading ? <Skeleton className="h-24 w-full" /> : (
        <div className="space-y-2">
          {items.map((item) => {
            const row = item as { id: string; title?: string; statement?: string; body?: string };
            return (
              <Card key={row.id}>
                <CardContent className="p-3 text-sm">
                  {row.title || row.statement || row.body || row.id}
                </CardContent>
              </Card>
            );
          })}
          {items.length === 0 && <p className="text-sm text-muted-foreground">No items yet.</p>}
        </div>
      )}
    </section>
  );
}
