import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import RisksPanel from "./risks-panel";

export default async function RisksPage({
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
      <RisksPanel projectId={projectId} />
    </Suspense>
  );
}
