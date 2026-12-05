"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuth } from "@/lib/auth";

export default function DashboardShell({ children }: { children: React.ReactNode }) {
  const { session, status, signOut } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (status === "anonymous") {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [status, router, pathname]);

  if (status === "loading") {
    return (
      <div className="mx-auto flex w-full max-w-6xl flex-1 items-center px-6 py-16 text-sm text-muted-foreground">
        Loading your workspace…
      </div>
    );
  }

  if (status === "anonymous" || !session) {
    return (
      <div className="mx-auto flex w-full max-w-6xl flex-1 items-center px-6 py-16 text-sm text-muted-foreground">
        Redirecting to sign in…
      </div>
    );
  }

  return (
    <div className="flex min-h-full flex-col">
      <header className="border-b border-border">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-4">
          <div className="flex items-center gap-6">
            <Link href="/dashboard" className="text-sm font-semibold tracking-tight">
              BriefReady Studio
            </Link>
            <span className="hidden text-sm text-muted-foreground sm:inline">
              {session.workspace.name}
            </span>
          </div>
          <div className="flex items-center gap-4 text-sm">
            <span className="text-muted-foreground">{session.user.display_name}</span>
            <button
              type="button"
              onClick={() => void signOut()}
              className="rounded-lg border border-border px-3 py-1.5 hover:bg-muted"
            >
              Sign out
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-8">{children}</main>
    </div>
  );
}
