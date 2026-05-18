# build/

Local build and verification scripts that mirror the GitHub Actions pipeline.
Every script here corresponds to a job in `.github/workflows/ci.yml` so you can
reproduce any CI failure on your machine before pushing.

| Script | Mirrors | What it does |
| --- | --- | --- |
| `build.sh` | `build` job | Clean `dist/`, run `uv build`, validate metadata with `twine check --strict`. |
| `verify.sh` | `verify-wheel` job | Install the built wheel in a throwaway venv, then smoke-test base install **and** `[all]` extras. |
| `ci.sh` | full pipeline | Run lint, type-check, tests, build, and verify in sequence. Use this before opening a PR. |
| `docs.sh` | Vercel build | Install Fumadocs deps in `docs/` and run `next build`. |
| `clean.sh` | — | Remove `dist/`, `.venv-verify/`, build caches, and `docs/.next`. |

## Conventions

- Every script is `bash` with `set -euo pipefail` and `cd` into the repo root, so
  invocation works from anywhere (`./build/ci.sh`, `bash build/ci.sh`, or
  `build/ci.sh` after `chmod +x`).
- `uv` is the only Python toolchain dependency. If it is missing, install via
  `curl -LsSf https://astral.sh/uv/install.sh | sh`.
- `verify.sh` and `docs.sh` shell out to `pnpm` for the docs site; install via
  `npm install -g pnpm` if missing.

## Quick reference

```bash
build/ci.sh        # Run before opening a PR
build/build.sh     # Just produce dist/ artifacts
build/verify.sh    # Confirm the wheel installs cleanly
build/docs.sh      # Sanity-check docs site build
build/clean.sh     # Wipe local artifacts
```
