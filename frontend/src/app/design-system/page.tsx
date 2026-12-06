"use client";

import { toast } from "sonner";

import { EvidenceQuote } from "@/components/evidence-quote";
import { MarketingLayout } from "@/components/layouts/marketing-layout";
import { MotionCard } from "@/components/motion-card";
import { REQUIREMENT_STATES, StatusBadge } from "@/components/status-badge";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";

export default function DesignSystemPage() {
  return (
    <MarketingLayout>
      <main className="mx-auto w-full max-w-6xl space-y-10 px-6 py-12">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-2">
            <p className="font-mono text-xs uppercase tracking-widest text-muted-foreground">
              UI Design System
            </p>
            <h1 className="font-heading text-4xl font-semibold tracking-tight">
              BriefReady Studio Design Tokens
            </h1>
            <p className="max-w-2xl text-sm text-muted-foreground">
              Reference tokens, typography pairing (Fraunces + Inter + Geist Mono),
              all nine WCAG AA requirement states, evidence blocks, and shared primitives.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground">Theme:</span>
            <ThemeToggle />
          </div>
        </header>

        <Separator />

        <section className="space-y-4">
          <h2 className="font-heading text-2xl font-semibold">
            1. Requirement-State Palette (9 States)
          </h2>
          <p className="text-sm text-muted-foreground">
            Every state pairs distinct semantic color, icon, and explicit label.
          </p>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {REQUIREMENT_STATES.map((state) => (
              <MotionCard key={state.key} className="p-4">
                <div className="flex items-center justify-between gap-2">
                  <StatusBadge status={state.key} size="md" />
                  <code className="font-mono text-xs text-muted-foreground">
                    {state.key}
                  </code>
                </div>
                <p className="mt-3 text-sm text-muted-foreground">
                  {state.description}
                </p>
              </MotionCard>
            ))}
          </div>
        </section>

        <section className="space-y-4">
          <h2 className="font-heading text-2xl font-semibold">
            2. Evidence Quote Primitives
          </h2>
          <div className="grid gap-4 md:grid-cols-2">
            <EvidenceQuote
              quote="Build an e-commerce website with online payment integration"
              verificationStatus="verified"
              matchKind="exact"
              charStart={0}
              charEnd={63}
              sourceId="src_original_request"
            />
            <EvidenceQuote
              quote="Make it modern and deliver ASAP"
              verificationStatus="interpretive"
              matchKind="normalized"
              charStart={65}
              charEnd={97}
              sourceId="src_original_request"
            />
          </div>
        </section>

        <section className="space-y-4">
          <h2 className="font-heading text-2xl font-semibold">
            3. Interactive Controls & Feedback
          </h2>
          <Card>
            <CardHeader>
              <CardTitle>Buttons, Inputs & Toast</CardTitle>
              <CardDescription>
                Shared shadcn/ui primitives bound to BriefReady tokens.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-6">
              <div className="flex flex-wrap gap-3">
                <Button onClick={() => toast.success("Evidence quote verified.")}>
                  Primary action
                </Button>
                <Button variant="secondary">Secondary</Button>
                <Button variant="outline">Outline</Button>
                <Button variant="ghost">Ghost</Button>
                <Button variant="destructive">Destructive</Button>
              </div>
              <div className="max-w-sm space-y-2">
                <Label htmlFor="ds-sample-input">Sample Project Name</Label>
                <Input id="ds-sample-input" placeholder="ABC Bakery Storefront" />
              </div>
            </CardContent>
          </Card>
        </section>
      </main>
    </MarketingLayout>
  );
}
