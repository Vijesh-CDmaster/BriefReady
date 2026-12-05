"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import {
  api,
  ApiError,
  PROJECT_STATUS_LABELS,
  PROJECT_TYPES,
  type Project,
  type Source,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

const TYPE_LABELS = new Map<string, string>(
  PROJECT_TYPES.map((type) => [type.value, type.label]),
);
const MAX_SOURCE_LENGTH = 200_000;

export default function ProjectPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const { session } = useAuth();

  const [project, setProject] = useState<Project | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [text, setText] = useState("");
  const [label, setLabel] = useState("Client request");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const [projectData, sourceData] = await Promise.all([
        api.getProject(projectId),
        api.listSources(projectId),
      ]);
      setProject(projectData);
      setSources(sourceData.items);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to load the project.");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    if (session) void load();
  }, [session, load]);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await api.createSource(projectId, {
        raw_text: text,
        label: label || null,
      });
      setSources((current) => [created, ...current]);
      setProject((current) =>
        current ? { ...current, source_count: current.source_count + 1 } : current,
      );
      setText("");
      setNotice(
        "Request stored verbatim. Its SHA-256 hash is now part of the evidence record.",
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to store the request.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return <p className="text-sm text-muted-foreground">Loading project…</p>;
  }

  if (!project) {
    return (
      <div className="space-y-3">
        <p role="alert" className="text-sm text-destructive">
          {error ?? "Project not found."}
        </p>
        <Link href="/dashboard" className="text-sm underline">
          Back to projects
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <div>
        <Link href="/dashboard" className="text-sm text-muted-foreground hover:underline">
          ← Back to projects
        </Link>
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold tracking-tight">{project.name}</h1>
          <span className="rounded-full border border-border px-2.5 py-0.5 text-xs">
            {PROJECT_STATUS_LABELS[project.status] ?? project.status}
          </span>
        </div>
        <p className="mt-1 text-sm text-muted-foreground">
          {project.client_label ?? "No client label"} ·{" "}
          {TYPE_LABELS.get(project.project_type) ?? project.project_type} ·{" "}
          {project.project_mode} mode
          {project.mode_source === "auto_detected" ? " (auto-detected)" : ""}
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <section className="rounded-xl border border-border p-5">
          <h2 className="text-base font-semibold">Add the client request</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Paste the message exactly as the client sent it — WhatsApp, email or a
            meeting note. It cannot be edited after saving, because it is the evidence
            behind every later decision.
          </p>

          <form onSubmit={handleSubmit} className="mt-4 space-y-3">
            <label className="block text-sm font-medium">
              Source label
              <input
                value={label}
                onChange={(event) => setLabel(event.target.value)}
                maxLength={200}
                className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
              />
            </label>

            <label className="block text-sm font-medium">
              Request text <span aria-hidden="true">*</span>
              <textarea
                required
                minLength={20}
                maxLength={MAX_SOURCE_LENGTH}
                rows={10}
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder="Hi, we need a modern bakery website with online payment, should be quick and cheap. Delivery by March."
                className="mt-1 w-full rounded-lg border border-border bg-background px-3 py-2 font-mono text-sm"
              />
            </label>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
              <span>
                {text.length.toLocaleString()} / {MAX_SOURCE_LENGTH.toLocaleString()}{" "}
                characters
              </span>
              {text.length > 0 && text.trim().length < 20 ? (
                <span role="alert">At least 20 characters required.</span>
              ) : null}
            </div>

            <p className="rounded-lg bg-muted/60 p-3 text-xs text-muted-foreground">
              Privacy: this text is stored locally in your PostgreSQL database. Nothing is
              sent to an external AI provider in this milestone.
            </p>

            {error ? (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            ) : null}
            {notice ? (
              <p role="status" className="text-sm text-emerald-600 dark:text-emerald-400">
                {notice}
              </p>
            ) : null}

            <button
              type="submit"
              disabled={busy || text.trim().length < 20}
              className="rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-60"
            >
              {busy ? "Saving…" : "Store request"}
            </button>
          </form>
        </section>

        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">
              Original request{sources.length === 1 ? "" : "s"}
            </h2>
            <span className="text-xs text-muted-foreground">{sources.length} total</span>
          </div>

          {sources.length === 0 ? (
            <p className="rounded-xl border border-dashed border-border p-6 text-sm text-muted-foreground">
              No request stored yet. The original text will appear here, read-only, with
              its integrity hash.
            </p>
          ) : null}

          {sources.map((source) => (
            <article key={source.id} className="rounded-xl border border-border p-4">
              <header className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium">{source.label ?? "Untitled source"}</p>
                <span className="rounded-full bg-muted px-2 py-0.5 text-xs">
                  {source.source.replaceAll("_", " ")}
                </span>
              </header>
              <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-muted/50 p-3 font-mono text-xs">
                {source.raw_content}
              </pre>
              <footer className="mt-3 space-y-1 text-xs text-muted-foreground">
                <p>
                  {source.raw_content.length.toLocaleString()} characters · received{" "}
                  {new Date(source.received_at).toLocaleString()}
                </p>
                <p className="break-all">SHA-256: {source.content_sha256}</p>
              </footer>
            </article>
          ))}
        </section>
      </div>
    </div>
  );
}
