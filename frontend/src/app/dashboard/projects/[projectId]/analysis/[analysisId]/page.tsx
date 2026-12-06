import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import AnalysisWorkspace from "./analysis-workspace";

export const instant = false;

export const metadata = { title: "Analysis · BriefReady Studio" };

export default async function AnalysisPage({
  params,
}: {
  params: Promise<{ projectId: string; analysisId: string }>;
}) {
  const { projectId, analysisId } = await params;
  return (
    <Suspense
      fallback={
        <div className="space-y-4">
          <Skeleton className="h-8 w-64" />
          <div className="grid gap-4 lg:grid-cols-3">
            <Skeleton className="h-96 rounded-xl" />
            <Skeleton className="h-96 rounded-xl" />
            <Skeleton className="h-96 rounded-xl" />
          </div>
        </div>
      }
    >
      <AnalysisWorkspace projectId={projectId} analysisId={analysisId} />
    </Suspense>
  );
}
