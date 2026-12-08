import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import ClarificationsPanel from "./clarifications-panel";

export default async function ClarificationsPage({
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
      <ClarificationsPanel projectId={projectId} />
    </Suspense>
  );
}
