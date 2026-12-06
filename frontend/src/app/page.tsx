import { ArrowRight } from "lucide-react";
import Link from "next/link";

import { Hero3DShowcase } from "@/components/landing/hero-3d-showcase";
import { InteractiveLandingSections } from "@/components/landing/interactive-sections";
import { MarketingLayout } from "@/components/layouts/marketing-layout";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export default function Home() {
  return (
    <MarketingLayout>
      <main className="mx-auto w-full max-w-6xl space-y-20 px-6 py-14 sm:py-18">
        <section className="grid items-center gap-10 lg:grid-cols-[1.05fr_1fr]">
          <div className="space-y-5">
            <Badge variant="secondary" className="font-mono text-[11px] uppercase">
              Evidence-driven scope intelligence
            </Badge>
            <h1 className="font-heading text-4xl font-semibold tracking-tight sm:text-5xl">
              Turn vague client requests into evidence-backed project briefs.
            </h1>
            <p className="max-w-xl text-base leading-relaxed text-muted-foreground sm:text-lg">
              BriefReady keeps every requirement tied to the client&apos;s exact
              words. If the client did not say it, BriefReady will not claim it —
              unresolved decisions stay visible as &ldquo;To be confirmed&rdquo;.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Button size="lg" nativeButton={false} render={<Link href="/dashboard" />}>
                Open the workspace
                <ArrowRight className="size-4" aria-hidden="true" />
              </Button>
              <Button
                variant="outline"
                size="lg"
                nativeButton={false}
                render={<Link href="/register" />}
              >
                Create an account
              </Button>
            </div>
          </div>

          <Hero3DShowcase />
        </section>

        <InteractiveLandingSections />
      </main>
    </MarketingLayout>
  );
}
