import "./global.css";
import { RootProvider } from "fumadocs-ui/provider";
import type { ReactNode } from "react";

export const metadata = {
  title: {
    template: "%s | Singularity",
    default: "Singularity — convention-based FastAPI microservices framework",
  },
  description:
    "A production-ready, modular Python backend framework built with FastAPI, Celery, SQLAlchemy, and Redis. Build scalable APIs with auto-discovered services, hooks, caching, inter-service RPC, and background tasks.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="flex min-h-screen flex-col">
        <RootProvider>{children}</RootProvider>
      </body>
    </html>
  );
}
