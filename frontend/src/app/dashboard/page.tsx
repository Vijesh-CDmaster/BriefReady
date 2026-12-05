"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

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

export default function DashboardPage() {
  const { session } = useAuth();
  const [state, setState] = useState<State>({ kind: "loading" });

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

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Projects</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Each project keeps the client&apos;s original request as immutable evidence.
          </p>
        </div>
        <Link
          href="/dashboard/projects/new"
          className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
        >
          New project
        </Link>
      </div>

      {state.kind === "loading" ? (
        <p className="text-sm text-muted-foreground">Loading projects…</p>
      ) : null}

      {state.kind === "error" ? (
        <p role="alert" className="text-sm text-destructive">
          {state.message}
        </p>
      ) : null}

      {state.kind === "loaded" && state.projects.length === 0 ? (
        <div className="rounded-xl border border-dashed border-border p-10 text-center">
          <h2 className="text-base font-semibold">No projects yet</h2>
          <p className="mx-auto mt-2 max-w-md text-sm text-muted-foreground">
            Create your first project, then paste the client request exactly as you
            received it. BriefReady will keep that text unchanged as the evidence record.
          </p>
          <Link
            href="/dashboard/projects/new"
            className="mt-4 inline-block rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground"
          >
            Create the first project
          </Link>
        </div>
      ) : null}

      {state.kind === "loaded" && state.projects.length > 0 ? (
        <div className="overflow-hidden rounded-xl border border-border">
          <table className="w-full text-left text-sm">
            <thead className="bg-muted/50 text-xs uppercase tracking-wide text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-medium">Project</th>
                <th className="px-4 py-3 font-medium">Client</th>
                <th className="px-4 py-3 font-medium">Type</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Requests</th>
                <th className="px-4 py-3 font-medium">Updated</th>
              </tr>
            </thead>
            <tbody>
              {state.projects.map((project) => (
                <tr key={project.id} className="border-t border-border">
                  <td className="px-4 py-3">
                    <Link
                      href={`/dashboard/projects/${project.id}`}
                      className="font-medium underline-offset-4 hover:underline"
                    >
                      {project.name}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {project.client_label ?? "—"}
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {TYPE_LABELS.get(project.project_type) ?? project.project_type}
                  </td>
                  <td className="px-4 py-3">
                    {PROJECT_STATUS_LABELS[project.status] ?? project.status}
                  </td>
                  <td className="px-4 py-3">{project.source_count}</td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {new Date(project.updated_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {state.kind === "loaded" ? (
        <p className="text-xs text-muted-foreground">
          {state.total} project{state.total === 1 ? "" : "s"} in this workspace.
        </p>
      ) : null}
    </div>
  );
}
