import { Suspense } from "react";

import DashboardShell from "./dashboard-shell";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense
      fallback={
        <div className="mx-auto flex w-full max-w-6xl flex-1 items-center px-6 py-16 text-sm text-muted-foreground">
          Loading your workspace…
        </div>
      }
    >
      <DashboardShell>{children}</DashboardShell>
    </Suspense>
  );
}
