"use client";

import {
  FolderKanban,
  FolderPlus,
  LogOut,
  Menu,
  Palette,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
} from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { CommandPalette } from "@/components/command-palette";
import { ThemeToggle } from "@/components/theme-toggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Project } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { PAGE_TRANSITION } from "@/lib/motion";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Projects", icon: FolderKanban, exact: true },
  { href: "/dashboard/projects/new", label: "New project", icon: FolderPlus, exact: true },
  { href: "/design-system", label: "Design System", icon: Palette, exact: false },
];

export default function DashboardShell({ children }: { children: React.ReactNode }) {
  const { session, status, signOut } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const prefersReduced = useReducedMotion();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [projects, setProjects] = useState<Project[]>([]);

  useEffect(() => {
    if (status === "anonymous") {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [status, router, pathname]);

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    api
      .listProjects(session.workspace.id)
      .then((data) => {
        if (!cancelled) setProjects(data.items);
      })
      .catch(() => {
        /* command palette project list is optional convenience */
      });
    return () => {
      cancelled = true;
    };
  }, [session, pathname]);

  if (status === "loading") {
    return (
      <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-6 px-6 py-10">
        <Skeleton className="h-10 w-64" />
        <div className="grid gap-4 sm:grid-cols-4">
          <Skeleton className="h-24 w-full rounded-xl" />
          <Skeleton className="h-24 w-full rounded-xl" />
          <Skeleton className="h-24 w-full rounded-xl" />
          <Skeleton className="h-24 w-full rounded-xl" />
        </div>
        <Skeleton className="h-64 w-full rounded-xl" />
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

  const navLinks = (isCollapsed: boolean, onNavigate?: () => void) => (
    <nav aria-label="Workspace navigation" className="flex flex-col gap-1 p-3">
      {NAV_ITEMS.map((item) => {
        const active = item.exact
          ? pathname === item.href
          : pathname.startsWith(item.href);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            title={isCollapsed ? item.label : undefined}
            className={cn(
              "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-sidebar-accent text-sidebar-accent-foreground"
                : "text-muted-foreground hover:bg-sidebar-accent/60 hover:text-foreground",
              isCollapsed && "justify-center px-2",
            )}
          >
            <Icon className="size-4 shrink-0" aria-hidden="true" />
            {!isCollapsed ? <span>{item.label}</span> : null}
          </Link>
        );
      })}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      {/* Desktop collapsible sidebar */}
      <aside
        className={cn(
          "hidden shrink-0 flex-col border-r border-sidebar-border bg-sidebar transition-[width] duration-200 md:flex",
          collapsed ? "w-16" : "w-60",
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-sidebar-border px-3">
          <Link
            href="/dashboard"
            className={cn(
              "flex items-center gap-2 overflow-hidden",
              collapsed && "justify-center",
            )}
          >
            <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <ShieldCheck className="size-4" aria-hidden="true" />
            </span>
            {!collapsed ? (
              <span className="truncate font-heading text-sm font-semibold tracking-tight">
                BriefReady
              </span>
            ) : null}
          </Link>

          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? (
              <PanelLeftOpen className="size-4" aria-hidden="true" />
            ) : (
              <PanelLeftClose className="size-4" aria-hidden="true" />
            )}
          </Button>
        </div>

        <div className="flex-1 overflow-y-auto">{navLinks(collapsed)}</div>

        {!collapsed ? (
          <div className="border-t border-sidebar-border p-3 text-xs text-muted-foreground">
            <p className="font-medium text-foreground">{session.workspace.name}</p>
            <p className="mt-0.5 capitalize">{session.workspace.role} workspace</p>
          </div>
        ) : null}
      </aside>

      {/* Mobile navigation sheet */}
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-64 p-0">
          <SheetHeader className="border-b border-border px-4 py-3.5">
            <SheetTitle className="flex items-center gap-2 font-heading text-base">
              <ShieldCheck className="size-4" aria-hidden="true" />
              BriefReady Studio
            </SheetTitle>
          </SheetHeader>
          {navLinks(false, () => setMobileOpen(false))}
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-border bg-[var(--surface-glass)] px-4 backdrop-blur-[var(--blur-glass)] sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <Button
              type="button"
              variant="outline"
              size="icon-sm"
              className="shrink-0 md:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
            >
              <Menu className="size-4" aria-hidden="true" />
            </Button>

            <div className="flex min-w-0 items-center gap-2">
              <span className="truncate text-sm font-medium">
                {session.workspace.name}
              </span>
              <Badge
                variant="secondary"
                className="hidden shrink-0 capitalize sm:inline-flex"
              >
                {session.workspace.role}
              </Badge>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <CommandPalette
              projects={projects}
              onSignOut={() => void signOut()}
            />
            <ThemeToggle />
            <span className="hidden text-xs text-muted-foreground lg:inline">
              {session.user.display_name}
            </span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label="Sign out"
              onClick={() => void signOut()}
            >
              <LogOut className="size-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Sign out</span>
            </Button>
          </div>
        </header>

        <motion.main
          key={pathname}
          initial={prefersReduced ? false : { y: 4 }}
          animate={{ y: 0 }}
          transition={PAGE_TRANSITION}
          className="mx-auto w-full max-w-6xl flex-1 px-4 py-7 sm:px-6"
        >
          {children}
        </motion.main>
      </div>
    </div>
  );
}
