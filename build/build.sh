#!/usr/bin/env bash
# Build sdist + wheel and validate distribution metadata.
# Mirrors `.github/workflows/ci.yml#build`.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "==> Cleaning dist/"
rm -rf dist

echo "==> uv build"
uv build

echo "==> Validating distribution metadata"
uv run --with twine twine check --strict dist/*

echo
echo "Built artifacts:"
ls -lh dist/
