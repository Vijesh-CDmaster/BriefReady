"use client";

import {
  FolderKanban,
  FolderPlus,
  LogOut,
  Moon,
  Palette,
  Search,
  Sun,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut,
} from "@/components/ui/command";
import type { Project } from "@/lib/api";

interface CommandPaletteProps {
  projects?: Project[];
  onSignOut: () => void;
}

export function CommandPalette({
  projects = [],
  onSignOut,
}: CommandPaletteProps) {
  const [open, setOpen] = useState(false);
  const router = useRouter();
  const { setTheme } = useTheme();

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((current) => !current);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function navigate(href: string) {
    setOpen(false);
    router.push(href);
  }

  return (
    <>
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={() => setOpen(true)}
        className="hidden h-8 w-56 shrink-0 justify-between gap-2 text-xs text-muted-foreground lg:inline-flex"
      >
        <span className="flex min-w-0 items-center gap-2">
          <Search className="size-3.5 shrink-0" aria-hidden="true" />
          <span className="truncate">Jump to project or action…</span>
        </span>
        <kbd className="shrink-0 rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] whitespace-nowrap">
          Ctrl K
        </kbd>
      </Button>

      <Button
        type="button"
        variant="outline"
        size="icon-sm"
        onClick={() => setOpen(true)}
        aria-label="Open command palette"
        className="shrink-0 lg:hidden"
      >
        <Search className="size-4" aria-hidden="true" />
      </Button>

      <CommandDialog open={open} onOpenChange={setOpen}>
        <Command>
          <CommandInput placeholder="Search projects, navigation, or theme…" />
          <CommandList>
            <CommandEmpty>No matching commands.</CommandEmpty>

            <CommandGroup heading="Navigation">
              <CommandItem onSelect={() => navigate("/dashboard")}>
                <FolderKanban className="size-4" aria-hidden="true" />
                <span>Projects Dashboard</span>
                <CommandShortcut>G D</CommandShortcut>
              </CommandItem>
              <CommandItem onSelect={() => navigate("/dashboard/projects/new")}>
                <FolderPlus className="size-4" aria-hidden="true" />
                <span>New Project</span>
                <CommandShortcut>G N</CommandShortcut>
              </CommandItem>
              <CommandItem onSelect={() => navigate("/design-system")}>
                <Palette className="size-4" aria-hidden="true" />
                <span>Design System Reference</span>
              </CommandItem>
            </CommandGroup>

            {projects.length > 0 ? (
              <>
                <CommandSeparator />
                <CommandGroup heading="Workspace Projects">
                  {projects.slice(0, 8).map((project) => (
                    <CommandItem
                      key={project.id}
                      onSelect={() => navigate(`/dashboard/projects/${project.id}`)}
                    >
                      <FolderKanban className="size-4" aria-hidden="true" />
                      <span>{project.name}</span>
                      {project.client_label ? (
                        <span className="ml-auto text-xs text-muted-foreground">
                          {project.client_label}
                        </span>
                      ) : null}
                    </CommandItem>
                  ))}
                </CommandGroup>
              </>
            ) : null}

            <CommandSeparator />
            <CommandGroup heading="Preferences & Session">
              <CommandItem
                onSelect={() => {
                  setTheme("light");
                  setOpen(false);
                }}
              >
                <Sun className="size-4" aria-hidden="true" />
                <span>Switch to Light Theme</span>
              </CommandItem>
              <CommandItem
                onSelect={() => {
                  setTheme("dark");
                  setOpen(false);
                }}
              >
                <Moon className="size-4" aria-hidden="true" />
                <span>Switch to Dark Theme</span>
              </CommandItem>
              <CommandItem
                onSelect={() => {
                  setOpen(false);
                  onSignOut();
                }}
              >
                <LogOut className="size-4" aria-hidden="true" />
                <span>Sign out</span>
              </CommandItem>
            </CommandGroup>
          </CommandList>
        </Command>
      </CommandDialog>
    </>
  );
}
