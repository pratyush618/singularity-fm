import Link from "next/link";

export default function HomePage() {
  return (
    <main className="mx-auto flex max-w-4xl flex-col items-center px-6 py-24 text-center">
      <h1 className="text-balance text-4xl font-semibold tracking-tight sm:text-5xl">
        Convention over configuration for{" "}
        <span className="text-fd-primary">FastAPI microservices</span>
      </h1>
      <p className="mt-6 max-w-2xl text-balance text-lg text-fd-muted-foreground">
        Singularity is a production-ready Python framework. Auto-discovered services, typed
        inter-service RPC, Celery-backed tasks, lifecycle hooks, and a testing harness — out of the
        box.
      </p>
      <div className="mt-10 flex flex-wrap items-center justify-center gap-3">
        <Link
          href="/docs/getting-started/installation"
          className="rounded-md bg-fd-primary px-5 py-2.5 text-sm font-medium text-fd-primary-foreground transition hover:opacity-90"
        >
          Get started
        </Link>
        <Link
          href="https://github.com/pratyush618/singularity-fm"
          className="rounded-md border border-fd-border px-5 py-2.5 text-sm font-medium transition hover:bg-fd-muted"
        >
          View on GitHub
        </Link>
      </div>
      <pre className="mt-12 rounded-md border border-fd-border bg-fd-card px-4 py-3 text-sm">
        <code>pip install singularity-fm</code>
      </pre>
    </main>
  );
}
