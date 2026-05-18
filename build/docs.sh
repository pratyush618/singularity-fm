#!/usr/bin/env bash
# Build the Fumadocs site under docs/.
# Mirrors the production build that Vercel runs from the docs/ project root.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/docs"

if ! command -v pnpm > /dev/null 2>&1; then
  echo "::error::pnpm is required. Install with: npm install -g pnpm" >&2
  exit 1
fi

echo "==> pnpm install (frozen lockfile)"
pnpm install --frozen-lockfile

echo "==> next build"
pnpm build

echo
echo "Docs build complete. Run 'pnpm start' from docs/ to preview at http://localhost:3000."
