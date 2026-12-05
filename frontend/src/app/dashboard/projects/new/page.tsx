"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import {
  api,
  ApiError,
  PROJECT_TYPES,
  type DetectionResult,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function NewProjectPage() {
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
      router.push(`/dashboard/projects/${project.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to create the project.");
      setBusy(false);
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <Link href="/dashboard" className="text-sm text-muted-foreground hover:underline">
          ← Back to projects
        </Link>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight">New project</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Name the engagement and choose the project type. You can correct the type later.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-4">
        <label className="block text-sm font-medium">
          Project name <span aria-hidden="true">*</span>
          <input
            required
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Bakery website"
            className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
          />
        </label>

        <label className="block text-sm font-medium">
          Client label
          <input
            value={clientLabel}
            onChange={(event) => setClientLabel(event.target.value)}
            placeholder="ABC Bakery"
            className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
          />
          <span className="mt-1 block text-xs font-normal text-muted-foreground">
            Optional. Used only as a label in this workspace.
          </span>
        </label>

        <label className="block text-sm font-medium">
          Description
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            rows={4}
            placeholder="Website redesign and online ordering for a local bakery."
            className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
          />
        </label>

        <div className="rounded-lg border border-border p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm font-medium">Project type</p>
              <p className="text-xs text-muted-foreground">
                Detection is rule-based, deterministic and explainable — never an AI guess.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void handleDetect()}
              disabled={detecting}
              className="rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-muted disabled:opacity-60"
            >
              {detecting ? "Detecting…" : "Detect from description"}
            </button>
          </div>

          <select
            value={projectType}
            onChange={(event) => {
              setProjectType(event.target.value);
              setDetection(null);
            }}
            className="mt-3 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
          >
            {PROJECT_TYPES.map((type) => (
              <option key={type.value} value={type.value}>
                {type.label}
              </option>
            ))}
          </select>

          {detection ? (
            <div className="mt-3 rounded-lg bg-muted/60 p-3 text-xs">
              <p className="font-medium">
                Detected {detection.project_type} · confidence{" "}
                {Math.round(detection.confidence * 100)}%
              </p>
              {detection.matched_signals.length > 0 ? (
                <p className="mt-1 text-muted-foreground">
                  Signals: {detection.matched_signals.join(", ")}
                </p>
              ) : (
                <p className="mt-1 text-muted-foreground">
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

        <div className="flex gap-3">
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-60"
          >
            {busy ? "Creating…" : "Create project"}
          </button>
          <Link
            href="/dashboard"
            className="rounded-lg border border-border px-4 py-2.5 text-sm font-medium hover:bg-muted"
          >
            Cancel
          </Link>
        </div>
      </form>
    </div>
  );
}
