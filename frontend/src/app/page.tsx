import Link from "next/link";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center gap-10 px-6 py-16">
      <header className="space-y-4">
        <p className="text-xs font-medium uppercase tracking-widest text-muted-foreground">
          Evidence-driven scope intelligence
        </p>
        <h1 className="max-w-2xl text-4xl font-semibold tracking-tight sm:text-5xl">
          Turn vague client requests into evidence-backed project briefs.
        </h1>
        <p className="max-w-2xl text-lg text-muted-foreground">
          BriefReady keeps every requirement tied to the client&apos;s exact words. If the
          client did not say it, BriefReady will not claim it — unresolved decisions stay
          visible as “To be confirmed”.
        </p>
        <div className="flex flex-wrap gap-3 pt-2">
          <Link
            href="/dashboard"
            className="rounded-lg bg-primary px-5 py-2.5 text-sm font-medium text-primary-foreground hover:opacity-90"
          >
            Open the workspace
          </Link>
          <Link
            href="/register"
            className="rounded-lg border border-border px-5 py-2.5 text-sm font-medium hover:bg-muted"
          >
            Create an account
          </Link>
        </div>
      </header>

      <section className="grid gap-4 sm:grid-cols-4">
        {[
          ["1. Capture", "Paste the request exactly as the client sent it."],
          ["2. Verify", "Detect the project type and preserve the original evidence."],
          ["3. Decide", "Requirements stay confirmed only when a quote supports them."],
          ["4. Deliver", "Approve a versioned brief and hand it over."],
        ].map(([title, body]) => (
          <div key={title} className="rounded-xl border border-border bg-card p-5">
            <h2 className="text-sm font-semibold">{title}</h2>
            <p className="mt-2 text-sm text-muted-foreground">{body}</p>
          </div>
        ))}
      </section>
    </main>
  );
}
