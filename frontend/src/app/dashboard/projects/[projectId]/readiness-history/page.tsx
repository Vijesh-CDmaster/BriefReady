import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import ReadinessHistoryPanel from "./readiness-history-panel";

export const metadata = { title: "Readiness history · BriefReady Studio" };

export default async function ReadinessHistoryPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
      <ReadinessHistoryPanel projectId={projectId} />
    </Suspense>
  );
}
