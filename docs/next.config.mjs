import { createMDX } from "fumadocs-mdx/next";

const withMDX = createMDX();

// Single source of truth for the deployment target — see lib/site.ts, which
// derives the same values for application code. basePath is whatever path
// prefix the site URL carries: empty on a custom domain, /<repo> on a
// GitHub project URL.
const siteUrl = process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000";
const basePath = new URL(siteUrl).pathname.replace(/\/$/, "");

/** @type {import('next').NextConfig} */
const config = {
  reactStrictMode: true,
  // Static HTML export — GitHub Pages runs no Node server.
  output: "export",
  basePath,
  // Emit `route/index.html` so nested paths resolve on a plain file host.
  trailingSlash: true,
  // next/image optimization requires a server.
  images: { unoptimized: true },
};

export default withMDX(config);
