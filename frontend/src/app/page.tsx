import { HealthStatus } from "@/components/health-status";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col justify-center gap-6 px-6 py-16">
      <header className="space-y-2">
        <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground">
          Development Foundation
        </p>
        <h1 className="text-3xl font-semibold tracking-tight">
          BriefReady Studio
        </h1>
        <p className="text-base text-muted-foreground">
          Evidence-driven project scope intelligence system. Core repository
          foundation initialized with Next.js, TypeScript, Tailwind CSS, and
          shadcn/ui.
        </p>
      </header>

      <HealthStatus />
    </main>
  );
}
