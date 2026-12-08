import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import MonitoringPanel from "./monitoring-panel";

export default async function MonitoringPage({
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
          <Skeleton className="h-64 w-full rounded-xl" />
        </div>
      }
    >
      <MonitoringPanel projectId={projectId} />
    </Suspense>
  );
}
