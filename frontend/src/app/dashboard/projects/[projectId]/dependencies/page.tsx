import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import DependenciesWorkspace from "./dependencies-workspace";

export const instant = false;
export const metadata = { title: "Dependencies · BriefReady Studio" };

export default async function DependenciesPage({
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
      <DependenciesWorkspace projectId={projectId} />
    </Suspense>
  );
}