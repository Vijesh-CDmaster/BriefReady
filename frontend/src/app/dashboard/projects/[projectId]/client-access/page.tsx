import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import ClientAccessPanel from "./client-access-panel";

export const metadata = { title: "Client access · BriefReady Studio" };

export default async function ClientAccessPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return (
    <Suspense
      fallback={
        <div className="space-y-4">
          <Skeleton className="h-8 w-56" />
          <Skeleton className="h-56 w-full rounded-xl" />
        </div>
      }
    >
      <ClientAccessPanel projectId={projectId} />
    </Suspense>
  );
}
