"use client";

import { Activity, ArrowLeft, FileText, History, Link2, Lock, MessageSquare, Play, ShieldAlert, Sparkles } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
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
  const [uploading, setUploading] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!session) return;
    let cancelled = false;

    Promise.all([api.getProject(projectId), api.listSources(projectId)])
      .then(([projectData, sourceData]) => {
        if (cancelled) return;
        setProject(projectData);
        setSources(sourceData.items);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : "Unable to load the project.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [session, projectId]);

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
      const msg =
        "Request stored verbatim. Its SHA-256 hash is now part of the evidence record.";
      setNotice(msg);
      toast.success("Client request stored verbatim.");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Unable to store the request.";
      setError(msg);
      toast.error(msg);
    } finally {
      setBusy(false);
    }
  }

  async function handleUpload(file: File) {
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const created = await api.uploadSource(projectId, file, label || null);
      setSources((current) => [created, ...current]);
      setProject((current) =>
        current ? { ...current, source_count: current.source_count + 1 } : current,
      );
      setNotice(`Uploaded ${file.name} and stored its extracted text as a source.`);
      toast.success("Document uploaded and text extracted.");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Unable to upload document.";
      setError(msg);
      toast.error(msg);
    } finally {
      setUploading(false);
    }
  }

  if (loading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-10 w-72" />
        <div className="grid gap-6 lg:grid-cols-2">
          <Skeleton className="h-96 rounded-xl" />
          <Skeleton className="h-96 rounded-xl" />
        </div>
      </div>
    );
  }

  if (!project) {
    return (
      <Card className="p-6">
        <p role="alert" className="text-sm text-destructive">
          {error ?? "Project not found."}
        </p>
        <div className="mt-4">
          <Button
            variant="outline"
            size="sm"
            nativeButton={false}
            render={<Link href="/dashboard" />}
          >
            Back to projects
          </Button>
        </div>
      </Card>
    );
  }

  return (
    <div className="space-y-7">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="size-3.5" aria-hidden="true" />
            Back to projects
          </Link>
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <h1 className="font-heading text-3xl font-semibold tracking-tight">
              {project.name}
            </h1>
            <Badge variant="outline">
              {PROJECT_STATUS_LABELS[project.status] ?? project.status}
            </Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground">
            {project.client_label ?? "No client label"} ·{" "}
            {TYPE_LABELS.get(project.project_type) ?? project.project_type} ·{" "}
            {project.project_mode} mode
            {project.mode_source === "auto_detected" ? " (auto-detected)" : ""}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/clarifications`} />}
          >
            <MessageSquare className="size-4" aria-hidden="true" />
            Review
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/client-access`} />}
          >
            <Link2 className="size-4" aria-hidden="true" />
            Client access
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/changes`} />}
          >
            <History className="size-4" aria-hidden="true" />
            Changes
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/readiness-history`} />}
          >
            <History className="size-4" aria-hidden="true" />
            Readiness history
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/risks`} />}
          >
            <ShieldAlert className="size-4" aria-hidden="true" />
            Risks
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/monitoring`} />}
          >
            <Activity className="size-4" aria-hidden="true" />
            Monitoring
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/reports`} />}
          >
            <FileText className="size-4" aria-hidden="true" />
            Reports
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/brief`} />}
          >
            <FileText className="size-4" aria-hidden="true" />
            Brief
          </Button>
          <Button
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/analyse`} />}
          >
            <Sparkles className="size-4" aria-hidden="true" />
            Analyse requests
          </Button>
          <Button
            variant="outline"
            nativeButton={false}
            render={<Link href={`/dashboard/projects/${projectId}/scope`} />}
          >
            Scope intelligence
          </Button>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Add client request</CardTitle>
            <CardDescription>
              Paste the message exactly as the client sent it — WhatsApp, email, or a
              meeting note. Saved requests are immutable evidence.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="source-label">Source label</Label>
                <Input
                  id="source-label"
                  value={label}
                  onChange={(event) => setLabel(event.target.value)}
                  maxLength={200}
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="source-text">
                  Request text <span aria-hidden="true">*</span>
                </Label>
                <Textarea
                  id="source-text"
                  required
                  minLength={20}
                  maxLength={MAX_SOURCE_LENGTH}
                  rows={10}
                  value={text}
                  onChange={(event) => setText(event.target.value)}
                  placeholder="Hi, we need a modern bakery website with online payment, should be quick and cheap. Delivery by March."
                  className="font-mono text-xs leading-relaxed"
                />
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span>
                    {text.length.toLocaleString()} / {MAX_SOURCE_LENGTH.toLocaleString()}{" "}
                    characters
                  </span>
                  {text.length > 0 && text.trim().length < 20 ? (
                    <span role="alert" className="text-destructive">
                      At least 20 characters required.
                    </span>
                  ) : null}
                </div>
              </div>

              <div className="flex items-start gap-2 rounded-lg border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
                <Lock className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                <span>
                  Original request text is preserved verbatim in PostgreSQL with a
                  SHA-256 integrity hash.
                </span>
              </div>

              {error ? (
                <p role="alert" className="text-sm text-destructive">
                  {error}
                </p>
              ) : null}
              {notice ? (
                <p
                  role="status"
                  className="rounded-lg border border-[var(--state-confirmed-border)] bg-[var(--state-confirmed-bg)] px-3 py-2 text-xs text-[var(--state-confirmed-fg)]"
                >
                  {notice}
                </p>
              ) : null}

              <Button
                type="submit"
                disabled={busy || text.trim().length < 20}
              >
                <FileText className="size-4" aria-hidden="true" />
                {busy ? "Saving…" : "Store request"}
              </Button>
            </form>
            <div className="mt-4 border-t border-border pt-4 space-y-2">
              <Label htmlFor="source-file">Upload document (PDF, DOCX, TXT)</Label>
              <input
                id="source-file"
                type="file"
                accept=".pdf,.docx,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
                disabled={uploading}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleUpload(f);
                  e.target.value = "";
                }}
                className="block w-full text-sm text-muted-foreground file:mr-3 file:rounded-md file:border file:border-input file:bg-background file:px-3 file:py-1.5 file:text-sm file:font-medium"
              />
              {uploading ? <p className="text-xs text-muted-foreground">Uploading and extracting text…</p> : null}
            </div>
          </CardContent>
        </Card>

        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-heading text-lg font-semibold">
              Original request{sources.length === 1 ? "" : "s"}
            </h2>
            <Badge variant="secondary">{sources.length} total</Badge>
          </div>

          {sources.length === 0 ? (
            <Card className="border-dashed p-6 text-sm text-muted-foreground">
              No request stored yet. Saved requests appear here, read-only, with
              their integrity hash.
            </Card>
          ) : null}

          {sources.map((source) => (
            <Card key={source.id}>
              <CardHeader className="pb-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <CardTitle className="text-sm">
                    {source.label ?? "Untitled source"}
                  </CardTitle>
                  <Badge variant="secondary">
                    {source.source.replaceAll("_", " ")}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/40 p-3 font-mono text-xs leading-relaxed">
                  {source.raw_content}
                </pre>
                {source.source_metadata ? (
                  <p className="text-xs text-muted-foreground">
                    {String(source.source_metadata.filename ?? "")}
                    {source.source_metadata.page_count
                      ? ` · ${source.source_metadata.page_count} page(s)`
                      : ""}
                  </p>
                ) : null}
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span>
                    {source.raw_content.length.toLocaleString()} chars ·{" "}
                    {new Date(source.received_at).toLocaleString()}
                  </span>
                  <Button
                    variant="outline"
                    size="xs"
                    nativeButton={false}
                    render={<Link href={`/dashboard/projects/${projectId}/analyse`} />}
                  >
                    <Play className="size-3" aria-hidden="true" />
                    Analyse
                  </Button>
                </div>
                <p className="break-all font-mono text-[11px] text-muted-foreground">
                  SHA-256: {source.content_sha256}
                </p>
              </CardContent>
            </Card>
          ))}
        </section>
      </div>
    </div>
  );
}
