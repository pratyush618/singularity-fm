import "./global.css";
import { RootProvider } from "fumadocs-ui/provider";
import type { Metadata } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans } from "next/font/google";
import type { ReactNode } from "react";
import { siteUrl, withBasePath } from "@/lib/site";

// Self-hosted at build time, so the static export ships the woff2 files
// itself and never calls out to Google at runtime.
const ibmPlexSans = IBM_Plex_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-ibm-plex-sans",
  display: "swap",
});

const ibmPlexMono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-ibm-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  title: {
    template: "%s | Singularity",
    default: "Singularity — convention-based FastAPI microservices framework",
  },
  description:
    "A production-ready, modular Python backend framework built with FastAPI, Celery, SQLAlchemy, and Redis. Build scalable APIs with auto-discovered services, hooks, caching, inter-service RPC, and background tasks.",
};

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      className={`${ibmPlexSans.variable} ${ibmPlexMono.variable}`}
      suppressHydrationWarning
    >
      <body className="flex min-h-screen flex-col font-sans">
        <RootProvider
          // Static export has no search API route to call — query the
          // prebuilt index from app/static.json instead. `fetch` is not
          // basePath-aware, so the prefix is applied explicitly.
          search={{ options: { type: "static", api: withBasePath("/static.json") } }}
        >
          {children}
        </RootProvider>
      </body>
    </html>
  );
}
