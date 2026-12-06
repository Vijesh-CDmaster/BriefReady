import { Suspense } from "react";

import NewProjectForm from "./new-project-form";

// The form is a Client Component, so it cannot be validated for instant
// navigation; opting this route out keeps the Instant check quiet while the
// dashboard layout keeps the Suspense boundary client rendering needs.
export const instant = false;

export default function NewProjectPage() {
  return (
    <Suspense fallback={<p className="text-sm text-muted-foreground">Loading…</p>}>
      <NewProjectForm />
    </Suspense>
  );
}
