import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import BriefPanel from "./brief-panel";

export const instant = false;

export const metadata = { title: "Brief · BriefReady Studio" };

export default async function BriefPage({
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
        </div>
      }
    >
      <BriefPanel projectId={projectId} />
    </Suspense>
  );
}
