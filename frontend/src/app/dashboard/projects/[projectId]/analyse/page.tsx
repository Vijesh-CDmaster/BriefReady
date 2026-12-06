import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import AnalysePanel from "./analyse-panel";

export const instant = false;

export const metadata = { title: "Analyse · BriefReady Studio" };

export default async function AnalysePage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return (
    <Suspense
      fallback={
        <div className="space-y-4">
          <Skeleton className="h-8 w-52" />
          <Skeleton className="h-44 w-full rounded-xl" />
          <Skeleton className="h-44 w-full rounded-xl" />
        </div>
      }
    >
      <AnalysePanel projectId={projectId} />
    </Suspense>
  );
}
