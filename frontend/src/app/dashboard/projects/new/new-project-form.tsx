"use client";

import { ArrowLeft, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  api,
  ApiError,
  PROJECT_TYPES,
  type DetectionResult,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function NewProjectForm() {
  const { session } = useAuth();
  const router = useRouter();

  const [name, setName] = useState("");
  const [clientLabel, setClientLabel] = useState("");
  const [description, setDescription] = useState("");
  const [projectType, setProjectType] = useState<string>("general");
  const [detection, setDetection] = useState<DetectionResult | null>(null);
  const [detecting, setDetecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleDetect() {
    if (!session || description.trim().length < 10) {
      setError("Add at least a sentence of description to detect the project type.");
      return;
    }
    setDetecting(true);
    setError(null);
    try {
      const result = await api.detectType(session.workspace.id, description);
      setDetection(result);
      setProjectType(result.project_type);
      toast.success(`Detected project type: ${result.project_type}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Detection failed.");
    } finally {
      setDetecting(false);
    }
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!session) return;
    setBusy(true);
    setError(null);
    try {
      const project = await api.createProject(session.workspace.id, {
        name,
        client_label: clientLabel || null,
        description: description || null,
        project_type: projectType,
      });
      toast.success("Project created.");
      router.push(`/dashboard/projects/${project.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to create the project.");
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          Back to projects
        </Link>
        <h1 className="mt-2 font-heading text-3xl font-semibold tracking-tight">
          New project
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Name the engagement and select a project type. You can adjust the type at any time.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Project metadata</CardTitle>
          <CardDescription>
            Required metadata for organizing client requests and evidence records.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="project-name">
                Project name <span aria-hidden="true">*</span>
              </Label>
              <Input
                id="project-name"
                required
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Bakery website"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="client-label">Client label</Label>
              <Input
                id="client-label"
                value={clientLabel}
                onChange={(event) => setClientLabel(event.target.value)}
                placeholder="ABC Bakery"
              />
              <p className="text-xs text-muted-foreground">
                Optional. Used only as a label inside this workspace.
              </p>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="project-description">Description</Label>
              <Textarea
                id="project-description"
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                rows={4}
                placeholder="Website redesign and online ordering for a local bakery."
              />
            </div>

            <div className="rounded-lg border border-border bg-muted/30 p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <Label htmlFor="project-type">Project type</Label>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    Rule-based, deterministic detection — never an unverified AI guess.
                  </p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void handleDetect()}
                  disabled={detecting}
                >
                  <Sparkles className="size-3.5" aria-hidden="true" />
                  {detecting ? "Detecting…" : "Detect from description"}
                </Button>
              </div>

              <select
                id="project-type"
                value={projectType}
                onChange={(event) => {
                  setProjectType(event.target.value);
                  setDetection(null);
                }}
                className="mt-3 h-9 w-full rounded-lg border border-input bg-background px-3 text-sm text-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50"
              >
                {PROJECT_TYPES.map((type) => (
                  <option key={type.value} value={type.value}>
                    {type.label}
                  </option>
                ))}
              </select>

              {detection ? (
                <div className="mt-3 rounded-lg border border-border bg-card p-3 text-xs">
                  <div className="flex items-center gap-2 font-medium">
                    <Badge variant="secondary">{detection.project_type}</Badge>
                    <span>
                      confidence {Math.round(detection.confidence * 100)}%
                    </span>
                  </div>
                  {detection.matched_signals.length > 0 ? (
                    <p className="mt-1.5 text-muted-foreground">
                      Signals: {detection.matched_signals.join(", ")}
                    </p>
                  ) : (
                    <p className="mt-1.5 text-muted-foreground">
                      No strong signals found, so the type stays general.
                    </p>
                  )}
                </div>
              ) : null}
            </div>

            {error ? (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            ) : null}

            <div className="flex flex-wrap gap-3 pt-2">
              <Button type="submit" disabled={busy}>
                {busy ? "Creating…" : "Create project"}
              </Button>
              <Button
                variant="outline"
                nativeButton={false}
                render={<Link href="/dashboard" />}
              >
                Cancel
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
