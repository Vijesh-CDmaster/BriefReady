import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import AdvancedPanel from "./advanced-panel";

export default async function AdvancedPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = await params;
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full rounded-xl" />}>
      <AdvancedPanel projectId={projectId} />
    </Suspense>
  );
}
