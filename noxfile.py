"""nox automation — cross-platform task runner.

Mirrors the GitHub Actions pipeline so any CI failure can be reproduced locally
on Linux, macOS, or Windows with a single command:

    uv run nox -l                # list sessions
    uv run nox -s lint           # ruff check + ruff format --check + mypy
    uv run nox -s tests          # pytest on the current interpreter
    uv run nox -s tests-3.13     # pytest pinned to a specific Python
    uv run nox -s build          # uv build + twine check --strict
    uv run nox -s verify         # install the wheel in a throwaway venv and smoke-test
    uv run nox -s docs_lint      # biome check + tsc --noEmit under docs/
    uv run nox -s docs_build     # next build under docs/ (mirrors Vercel)
    uv run nox -s ci             # full pipeline (default)
    uv run nox -s clean          # remove build artifacts and tool caches

The noxfile is pure Python and uses `uv` as the venv backend, so it works
identically on every OS we support.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import nox

ROOT = Path(__file__).parent
PACKAGE = "singularity"
PYTHON_VERSIONS = ["3.12", "3.13"]

nox.options.default_venv_backend = "uv"
nox.options.reuse_existing_virtualenvs = True
nox.options.sessions = ["lint", "tests", "build", "verify"]


def _sync(session: nox.Session) -> None:
  """Materialize the project deps into the session venv using uv."""
  session.run_install(
    "uv",
    "sync",
    "--all-extras",
    "--dev",
    env={"UV_PROJECT_ENVIRONMENT": session.virtualenv.location},
    external=True,
  )


def _pnpm(session: nox.Session, *args: str) -> None:
  """Run pnpm under docs/. Errors clearly if pnpm is not installed."""
  pnpm = shutil.which("pnpm")
  if pnpm is None:
    session.error("pnpm is required. Install with: npm install -g pnpm")
  session.run(pnpm, *args, external=True)


# ── Python lint, types, tests ─────────────────────────────────────────────


@nox.session(python="3.12")
def lint(session: nox.Session) -> None:
  """Ruff lint + format check + mypy."""
  _sync(session)
  session.run("ruff", "check", PACKAGE)
  session.run("ruff", "format", "--check", PACKAGE)
  session.run("mypy", PACKAGE)


@nox.session(python=PYTHON_VERSIONS)
def tests(session: nox.Session) -> None:
  """Run the pytest suite."""
  _sync(session)
  session.run("pytest", "-q", *session.posargs)


# ── Build + verify the wheel ──────────────────────────────────────────────


@nox.session(python="3.12")
def build(session: nox.Session) -> None:
  """Build sdist + wheel and validate distribution metadata."""
  dist = ROOT / "dist"
  if dist.exists():
    shutil.rmtree(dist)
  session.run("uv", "build", external=True)
  session.install("twine")
  artifacts = sorted(str(p) for p in (*dist.glob("*.whl"), *dist.glob("*.tar.gz")))
  if not artifacts:
    session.error("uv build produced no wheel/sdist artifacts")
  session.run("twine", "check", "--strict", *artifacts)


@nox.session(python="3.12")
def verify(session: nox.Session) -> None:
  """Install the built wheel in a clean venv and smoke-test base + [all] extras."""
  dist = ROOT / "dist"
  wheels = sorted(dist.glob("*.whl"))
  if not wheels:
    session.error("No wheel found in dist/. Run `nox -s build` first.")
  wheel = wheels[0]

  session.install("--only-binary=:all:", str(wheel))

  # cwd into dist/ so the installed wheel imports, not the in-tree
  # `singularity/` package (which would otherwise shadow it on sys.path).
  session.chdir(dist)
  session.run(
    "python",
    "-c",
    (
      "import singularity\n"
      "print('singularity-fm', singularity.__version__)\n"
      "assert singularity.__version__ != '0.0.0+unknown', 'package metadata missing'"
    ),
    env={"PYTHONDONTWRITEBYTECODE": "1"},
  )
  session.run("singularity", "--help", silent=True)

  session.install(f"{wheel.as_posix()}[all]")
  session.run(
    "python",
    "-c",
    (
      "import singularity\n"
      "print('TaskRunner', singularity.TaskRunner.__name__)\n"
      "print('BaseScript', singularity.BaseScript.__name__)\n"
      "print('JWTBearer ', singularity.JWTBearer.__name__)"
    ),
  )


# ── Docs ──────────────────────────────────────────────────────────────────


@nox.session(python=False)
def docs_install(session: nox.Session) -> None:
  """Install docs deps with a frozen lockfile."""
  session.chdir(ROOT / "docs")
  _pnpm(session, "install", "--frozen-lockfile")


@nox.session(python=False)
def docs_lint(session: nox.Session) -> None:
  """Biome lint + tsc typecheck for the docs site."""
  session.chdir(ROOT / "docs")
  _pnpm(session, "install", "--frozen-lockfile")
  _pnpm(session, "exec", "biome", "check", ".")
  _pnpm(session, "exec", "tsc", "--noEmit")


@nox.session(python=False)
def docs_build(session: nox.Session) -> None:
  """Production build of the Fumadocs site (mirrors Vercel)."""
  session.chdir(ROOT / "docs")
  _pnpm(session, "install", "--frozen-lockfile")
  _pnpm(session, "build")


# ── Composite + housekeeping ──────────────────────────────────────────────


@nox.session(python=False)
def ci(session: nox.Session) -> None:
  """Full local CI run: lint → tests → build → verify → docs_lint."""
  session.notify("lint")
  session.notify("tests")
  session.notify("build")
  session.notify("verify")
  session.notify("docs_lint")


@nox.session(python=False)
def clean(session: nox.Session) -> None:
  """Remove build artifacts and tool caches."""
  targets = [
    "dist",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".nox",
    "docs/.next",
    "docs/.source",
    "docs/out",
  ]
  for rel in targets:
    target = ROOT / rel
    if target.exists():
      session.log(f"removing {rel}")
      shutil.rmtree(target, ignore_errors=True)

  skip_parts = {".git", "node_modules", ".venv"}
  for cache in ROOT.rglob("__pycache__"):
    if any(part in skip_parts for part in cache.parts):
      continue
    shutil.rmtree(cache, ignore_errors=True)

  session.log("clean")


# Bail out cleanly if invoked without uv on PATH.
if __name__ == "__main__" and shutil.which("uv") is None:
  print("error: uv is required to run nox sessions for this project.", file=sys.stderr)
  print("install with: curl -LsSf https://astral.sh/uv/install.sh | sh", file=sys.stderr)
  sys.exit(1)
