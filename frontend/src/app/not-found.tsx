import { FileQuestion } from "lucide-react";
import Link from "next/link";

import { MarketingLayout } from "@/components/layouts/marketing-layout";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export default function NotFound() {
  return (
    <MarketingLayout>
      <main className="mx-auto flex w-full max-w-lg flex-1 items-center px-6 py-16">
        <Card className="w-full shadow-[var(--shadow-card)]">
          <CardHeader>
            <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-muted text-muted-foreground">
              <FileQuestion className="size-5" aria-hidden="true" />
            </div>
            <CardTitle className="font-heading text-2xl">Page not found</CardTitle>
            <CardDescription>
              The requested BriefReady Studio route does not exist or may have moved.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-3">
            <Button nativeButton={false} render={<Link href="/dashboard" />}>
              Go to dashboard
            </Button>
            <Button variant="outline" nativeButton={false} render={<Link href="/" />}>
              Back to home
            </Button>
          </CardContent>
        </Card>
      </main>
    </MarketingLayout>
  );
}
