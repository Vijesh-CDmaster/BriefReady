import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import ScopeWorkspace from "./scope-workspace";

export const instant = false;
export const metadata = { title: "Scope intelligence · BriefReady Studio" };

export default async function ScopePage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return (
    <Suspense
      fallback={
        <div className="space-y-4">
          <Skeleton className="h-8 w-64" />
          <Skeleton className="h-96 rounded-xl" />
        </div>
      }
    >
      <ScopeWorkspace projectId={projectId} />
    </Suspense>
  );
}
