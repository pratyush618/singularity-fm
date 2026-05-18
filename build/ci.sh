#!/usr/bin/env bash
# Run the full local CI sequence: lint, type-check, tests, build, verify.
# Use this before opening a PR — anything CI catches will fail here too.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

step() { printf "\n\033[1;34m==> %s\033[0m\n" "$1"; }

step "uv sync --all-extras --dev"
uv sync --all-extras --dev

step "Lint (ruff)"
uv run ruff check singularity

step "Type-check (mypy)"
uv run mypy singularity

step "Tests (pytest)"
uv run pytest -q

step "Build"
bash "$ROOT/build/build.sh"

step "Verify wheel"
bash "$ROOT/build/verify.sh"

step "All checks passed"
