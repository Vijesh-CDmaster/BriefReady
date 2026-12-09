"use client";

import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function LibraryPage() {
  const { session } = useAuth();
  const [statement, setStatement] = useState("");
  const [items, setItems] = useState<{ id: string; statement: string }[]>([]);

  const load = useCallback(async () => {
    if (!session) return;
    setItems((await api.listLibrary()).items);
  }, [session]);
  useEffect(() => { void (async () => { await load(); })(); }, [load]);

  const create = async () => {
    if (!statement.trim()) return;
    await api.createLibraryItem({ statement });
    setStatement("");
    await load();
  };

  return (
    <section className="space-y-4 p-6">
      <h1 className="text-2xl font-semibold">Requirement library</h1>
      <div className="flex gap-2">
        <Input value={statement} onChange={(e) => setStatement(e.target.value)} placeholder="Requirement statement" />
        <Button onClick={create}>Save</Button>
      </div>
      <div className="space-y-2">
        {items.map((i) => (
          <Card key={i.id}><CardContent className="p-3 text-sm">{i.statement}</CardContent></Card>
        ))}
      </div>
    </section>
  );
}
