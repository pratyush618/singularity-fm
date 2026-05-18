#!/usr/bin/env bash
# Remove local build artifacts and caches. Safe to run anytime.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

paths=(
  dist
  build/_out
  .venv-verify
  .pytest_cache
  .mypy_cache
  .ruff_cache
  docs/.next
  docs/.source
  docs/out
)

for p in "${paths[@]}"; do
  if [ -e "$p" ]; then
    echo "removing $p"
    rm -rf "$p"
  fi
done

# Remove __pycache__ directories
find . -type d -name __pycache__ -not -path "./.git/*" -not -path "./node_modules/*" -not -path "./docs/node_modules/*" -prune -exec rm -rf {} +

echo "Clean."
