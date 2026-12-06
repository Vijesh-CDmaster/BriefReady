"use client";

import {
  ArrowRight,
  CheckCircle2,
  FileText,
  FolderKanban,
  FolderPlus,
  Search,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { AnimatedNumber } from "@/components/animated-number";
import { MotionCard } from "@/components/motion-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  api,
  ApiError,
  PROJECT_STATUS_LABELS,
  PROJECT_TYPES,
  type Project,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

const TYPE_LABELS = new Map<string, string>(
  PROJECT_TYPES.map((type) => [type.value, type.label]),
);

type State =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "loaded"; projects: Project[]; total: number };

export default function DashboardHome() {
  const { session } = useAuth();
  const [state, setState] = useState<State>({ kind: "loading" });
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    api
      .listProjects(session.workspace.id)
      .then((data) => {
        if (cancelled) return;
        setState({ kind: "loaded", projects: data.items, total: data.total });
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setState({
          kind: "error",
          message:
            error instanceof ApiError ? error.message : "Unable to load projects.",
        });
      });
    return () => {
      cancelled = true;
    };
  }, [session]);

  const metrics = useMemo(() => {
    if (state.kind !== "loaded") {
      return { total: 0, active: 0, requests: 0, approved: 0 };
    }
    return {
      total: state.total,
      active: state.projects.filter(
        (p) => p.status === "analyzing" || p.status === "in_review",
      ).length,
      requests: state.projects.reduce((sum, p) => sum + p.source_count, 0),
      approved: state.projects.filter((p) => p.status === "approved").length,
    };
  }, [state]);

  const filtered = useMemo(() => {
    if (state.kind !== "loaded") return [];
    const normalized = query.trim().toLowerCase();
    return state.projects.filter((project) => {
      if (statusFilter !== "all" && project.status !== statusFilter) return false;
      if (!normalized) return true;
      return (
        project.name.toLowerCase().includes(normalized) ||
        (project.client_label ?? "").toLowerCase().includes(normalized)
      );
    });
  }, [state, query, statusFilter]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-heading text-3xl font-semibold tracking-tight">
            Workspace Projects
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Every project keeps the client&apos;s original wording unchanged as verifiable evidence.
          </p>
        </div>
        {state.kind === "loaded" && state.projects.length > 0 ? (
          <Button nativeButton={false} render={<Link href="/dashboard/projects/new" />}>
            <FolderPlus className="size-4" aria-hidden="true" />
            New project
          </Button>
        ) : null}
      </div>

      {/* Real-data stat cards */}
      {state.kind === "loading" ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
          <Skeleton className="h-24 rounded-xl" />
        </div>
      ) : state.kind === "loaded" ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <MotionCard className="p-4">
            <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
              <span>Total Projects</span>
              <FolderKanban className="size-4" aria-hidden="true" />
            </div>
            <p className="mt-2 font-heading text-3xl font-semibold">
              <AnimatedNumber value={metrics.total} />
            </p>
          </MotionCard>

          <MotionCard className="p-4">
            <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
              <span>In Review / Analysing</span>
              <Sparkles className="size-4" aria-hidden="true" />
            </div>
            <p className="mt-2 font-heading text-3xl font-semibold">
              <AnimatedNumber value={metrics.active} />
            </p>
          </MotionCard>

          <MotionCard className="p-4">
            <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
              <span>Preserved Requests</span>
              <FileText className="size-4" aria-hidden="true" />
            </div>
            <p className="mt-2 font-heading text-3xl font-semibold">
              <AnimatedNumber value={metrics.requests} />
            </p>
          </MotionCard>

          <MotionCard className="p-4">
            <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
              <span>Approved Baselines</span>
              <CheckCircle2 className="size-4" aria-hidden="true" />
            </div>
            <p className="mt-2 font-heading text-3xl font-semibold">
              <AnimatedNumber value={metrics.approved} />
            </p>
          </MotionCard>
        </div>
      ) : null}

      {state.kind === "error" ? (
        <Card className="border-destructive/40 bg-[var(--state-missing-bg)] p-4 text-sm text-[var(--state-missing-fg)]">
          <p role="alert">{state.message}</p>
        </Card>
      ) : null}

      {/* Single-CTA empty state with visual transformation diagram + 3-step strip */}
      {state.kind === "loaded" && state.projects.length === 0 ? (
        <Card className="border-dashed p-8 sm:p-10">
          <CardContent className="mx-auto flex max-w-2xl flex-col items-center p-0 text-center">
            <div
              aria-hidden="true"
              className="mb-6 flex items-center gap-3 rounded-2xl border border-border bg-muted/40 px-5 py-3 shadow-xs"
            >
              <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs text-muted-foreground">
                <FileText className="size-4 text-[var(--state-unclear-fg)]" />
                <span>&ldquo;Modern site ASAP&rdquo;</span>
              </div>
              <ArrowRight className="size-4 text-muted-foreground" />
              <div className="flex items-center gap-2 rounded-lg border border-[var(--state-confirmed-border)] bg-[var(--state-confirmed-bg)] px-3 py-2 text-xs font-medium text-[var(--state-confirmed-fg)]">
                <ShieldCheck className="size-4" />
                <span>Verified Scope</span>
              </div>
            </div>

            <h2 className="font-heading text-2xl font-semibold tracking-tight">
              Start your first evidence-locked project
            </h2>
            <p className="mt-2 max-w-md text-sm text-muted-foreground">
              Paste a client&apos;s raw WhatsApp, email, or meeting message. BriefReady
              keeps the original text immutable and proves every requirement with a quote.
            </p>

            <div className="mt-6">
              <Button size="lg" nativeButton={false} render={<Link href="/dashboard/projects/new" />}>
                <FolderPlus className="size-4" aria-hidden="true" />
                Create your first project
              </Button>
            </div>

            <div className="mt-8 grid w-full gap-3 border-t border-border pt-6 text-left sm:grid-cols-3">
              {[
                ["1. Capture", "Store the client's raw request with a SHA-256 hash."],
                ["2. Verify", "Extract requirements locked to exact verified quotes."],
                ["3. Decide", "Surface vague terms and missing decisions before building."],
              ].map(([step, desc]) => (
                <div key={step} className="rounded-lg border border-border bg-muted/30 p-3">
                  <p className="text-xs font-semibold">{step}</p>
                  <p className="mt-1 text-xs text-muted-foreground">{desc}</p>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      ) : null}

      {/* Search, filter & project list */}
      {state.kind === "loaded" && state.projects.length > 0 ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="relative w-full max-w-xs">
              <Search
                className="pointer-events-none absolute top-2.5 left-2.5 size-4 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                type="search"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Filter by project or client…"
                aria-label="Filter projects"
                className="h-9 pl-8"
              />
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {["all", ...Object.keys(PROJECT_STATUS_LABELS)].map((statusKey) => (
                <Button
                  key={statusKey}
                  type="button"
                  size="xs"
                  variant={statusFilter === statusKey ? "default" : "outline"}
                  onClick={() => setStatusFilter(statusKey)}
                >
                  {statusKey === "all"
                    ? "All"
                    : (PROJECT_STATUS_LABELS[statusKey] ?? statusKey)}
                </Button>
              ))}
            </div>
          </div>

          {filtered.length === 0 ? (
            <Card className="p-8 text-center text-sm text-muted-foreground">
              No projects match your current filter.
            </Card>
          ) : (
            <Card className="overflow-hidden py-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Project</TableHead>
                    <TableHead>Client</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Requests</TableHead>
                    <TableHead>Updated</TableHead>
                    <TableHead className="text-right">Action</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filtered.map((project) => (
                    <TableRow key={project.id} className="group">
                      <TableCell className="font-medium">
                        <Link
                          href={`/dashboard/projects/${project.id}`}
                          className="underline-offset-4 hover:underline"
                        >
                          {project.name}
                        </Link>
                      </TableCell>
                      <TableCell className="text-muted-foreground">
                        {project.client_label ?? "—"}
                      </TableCell>
                      <TableCell>
                        <Badge variant="secondary">
                          {TYPE_LABELS.get(project.project_type) ?? project.project_type}
                        </Badge>
                      </TableCell>
                      <TableCell>
                        <Badge variant="outline">
                          {PROJECT_STATUS_LABELS[project.status] ?? project.status}
                        </Badge>
                      </TableCell>
                      <TableCell>{project.source_count}</TableCell>
                      <TableCell className="text-xs text-muted-foreground">
                        {new Date(project.updated_at).toLocaleString()}
                      </TableCell>
                      <TableCell className="text-right">
                        <Link
                          href={`/dashboard/projects/${project.id}`}
                          className="inline-flex items-center gap-1 text-xs font-medium text-muted-foreground transition-colors group-hover:text-foreground"
                        >
                          Open
                          <ArrowRight
                            className="size-3.5 transition-transform group-hover:translate-x-0.5"
                            aria-hidden="true"
                          />
                        </Link>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Card>
          )}

          <p className="text-xs text-muted-foreground">
            Showing {filtered.length} of {state.total} project
            {state.total === 1 ? "" : "s"} in this workspace.
          </p>
        </div>
      ) : null}
    </div>
  );
}
