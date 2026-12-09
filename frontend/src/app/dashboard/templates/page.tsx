"use client";

import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type Template = {
  id: string;
  name: string;
  description: string | null;
  project_type: string;
  categories?: string[];
  questions?: string[];
  deliverables?: string[];
  brief_sections?: string[];
};

export default function TemplatesPage() {
  const { session } = useAuth();
  const [name, setName] = useState("");
  const [projectType, setProjectType] = useState("general");
  const [categories, setCategories] = useState("");
  const [questions, setQuestions] = useState("");
  const [deliverables, setDeliverables] = useState("");
  const [sections, setSections] = useState("");
  const [items, setItems] = useState<Template[]>([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!session) return;
    setItems((await api.listTemplates()).items as Template[]);
  }, [session]);
  useEffect(() => { void (async () => { await load(); })(); }, [load]);

  const split = (v: string) => v.split(",").map((s) => s.trim()).filter(Boolean);

  const create = async () => {
    if (!name.trim()) return;
    setBusy(true);
    try {
      await api.createTemplate({
        name,
        project_type: projectType,
        categories: split(categories),
        questions: split(questions),
        deliverables: split(deliverables),
        brief_sections: split(sections),
      });
      setName("");
      setCategories("");
      setQuestions("");
      setDeliverables("");
      setSections("");
      await load();
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    await api.deleteTemplate(id);
    await load();
  };

  const edit = async (t: Template) => {
    const newName = window.prompt("Template name", t.name);
    if (newName === null) return;
    await api.updateTemplate(t.id, { name: newName });
    await load();
  };

  const createProject = async (t: Template) => {
    if (!session) return;
    const pname = window.prompt("New project name", t.name + " project");
    if (!pname) return;
    const res = await api.createProjectFromTemplate({
      template_id: t.id,
      workspace_id: session.workspace.id,
      name: pname,
      project_type: t.project_type,
    });
    window.alert("Created project " + res.id);
  };

  return (
    <section className="space-y-4 p-6">
      <h1 className="text-2xl font-semibold">Project templates</h1>
      <div className="grid gap-2 md:grid-cols-2">
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Template name" />
        <Input value={projectType} onChange={(e) => setProjectType(e.target.value)} placeholder="Project type" />
        <Input value={categories} onChange={(e) => setCategories(e.target.value)} placeholder="Categories (comma)" />
        <Input value={questions} onChange={(e) => setQuestions(e.target.value)} placeholder="Questions (comma)" />
        <Input value={deliverables} onChange={(e) => setDeliverables(e.target.value)} placeholder="Deliverables (comma)" />
        <Input value={sections} onChange={(e) => setSections(e.target.value)} placeholder="Brief sections (comma)" />
      </div>
      <Button onClick={create} disabled={busy}>{busy ? "Creating…" : "Create template"}</Button>
      <div className="space-y-2">
        {items.map((t) => (
          <Card key={t.id}>
            <CardContent className="flex items-center justify-between p-3 text-sm">
              <div>
                <div className="font-medium">{t.name}</div>
                <div className="text-muted-foreground">{t.project_type} · {(t.categories || []).join(", ")}</div>
              </div>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" onClick={() => edit(t)}>Edit</Button>
                <Button size="sm" variant="outline" onClick={() => createProject(t)}>Use</Button>
                <Button size="sm" variant="destructive" onClick={() => remove(t.id)}>Delete</Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </section>
  );
}
