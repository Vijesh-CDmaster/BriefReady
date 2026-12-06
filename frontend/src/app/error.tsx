"use client";

import { AlertTriangle, RefreshCw } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export default function GlobalSegmentError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-lg items-center px-6 py-16">
      <Card className="w-full shadow-[var(--shadow-card)]">
        <CardHeader>
          <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-[var(--state-missing-bg)] text-[var(--state-missing-fg)]">
            <AlertTriangle className="size-5" aria-hidden="true" />
          </div>
          <CardTitle className="font-heading text-2xl">Something went wrong</CardTitle>
          <CardDescription>
            {error.message || "An unexpected client rendering error occurred."}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-3">
          <Button type="button" onClick={reset}>
            <RefreshCw className="size-4" aria-hidden="true" />
            Try again
          </Button>
          <Button variant="outline" nativeButton={false} render={<Link href="/dashboard" />}>
            Return to dashboard
          </Button>
        </CardContent>
      </Card>
    </main>
  );
}
