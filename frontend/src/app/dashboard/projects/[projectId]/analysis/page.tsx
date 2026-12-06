import { redirect } from "next/navigation";

export const instant = false;

/**
 * `/projects/{id}/analysis` without a run id is the entry point: send the user
 * to the analyse panel, which lists sources and previous runs.
 */
export default async function AnalysisIndexPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  redirect(`/dashboard/projects/${projectId}/analyse`);
}
