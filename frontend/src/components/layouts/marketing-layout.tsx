import { ShieldCheck } from "lucide-react";
import Link from "next/link";

import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";

export function MarketingLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col overflow-x-clip bg-background text-foreground">
      <header className="sticky top-0 z-40 border-b border-border bg-[var(--surface-glass)] backdrop-blur-[var(--blur-glass)]">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-2 px-4 py-3.5 sm:gap-4 sm:px-6">
          <Link
            href="/"
            className="flex min-w-0 items-center gap-2 text-sm font-semibold tracking-tight"
          >
            <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <ShieldCheck className="size-4" aria-hidden="true" />
            </span>
            <span className="truncate font-heading text-base font-semibold">
              BriefReady<span className="hidden sm:inline"> Studio</span>
            </span>
          </Link>

          <nav
            aria-label="Primary navigation"
            className="flex shrink-0 items-center gap-1.5 sm:gap-3"
          >
            <Link
              href="/design-system"
              className="hidden text-sm text-muted-foreground transition-colors hover:text-foreground sm:inline-block"
            >
              Design System
            </Link>
            <ThemeToggle />
            <Button variant="ghost" size="sm" nativeButton={false} render={<Link href="/login" />}>
              Sign in
            </Button>
            <Button size="sm" nativeButton={false} render={<Link href="/dashboard" />}>
              Workspace
            </Button>
          </nav>
        </div>
      </header>

      <div className="flex flex-1 flex-col">{children}</div>

      <footer className="border-t border-border bg-muted/30">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-xs text-muted-foreground sm:px-6">
          <p>
            BriefReady Studio — The LLM proposes. Deterministic code verifies.
            The human approves.
          </p>
          <div className="flex items-center gap-4">
            <Link href="/design-system" className="hover:text-foreground">
              Design System
            </Link>
            <Link href="/dashboard" className="hover:text-foreground">
              Workspace
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
