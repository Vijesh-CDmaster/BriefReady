import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import AuditHistoryPanel from "./audit-history-panel";

export const metadata = { title: "Audit history · BriefReady Studio" };

export default async function AuditHistoryPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
      <AuditHistoryPanel projectId={projectId} />
    </Suspense>
  );
}
