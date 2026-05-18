#!/usr/bin/env bash
# Install the built wheel in a throwaway venv and smoke-test it.
# Mirrors `.github/workflows/ci.yml#verify-wheel`.
#
# Optional first arg: Python version (default 3.12).
#   build/verify.sh         # uses 3.12
#   build/verify.sh 3.13    # uses 3.13
set -euo pipefail

PYTHON_VERSION="${1:-3.12}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! ls dist/*.whl > /dev/null 2>&1; then
  echo "::error::No wheel found in dist/. Run build/build.sh first." >&2
  exit 1
fi

VENV_DIR="${ROOT}/.venv-verify"
trap 'rm -rf "$VENV_DIR"' EXIT

echo "==> Creating throwaway venv (python ${PYTHON_VERSION})"
uv venv "$VENV_DIR" --python "$PYTHON_VERSION" --quiet
PY="${VENV_DIR}/bin/python"
CLI="${VENV_DIR}/bin/singularity"

echo "==> Installing built wheel (binary-only)"
uv pip install --python "$PY" --quiet --only-binary=:all: dist/*.whl

echo "==> Smoke-test: base install"
(cd /tmp && "$PY" -c "
import singularity
print('singularity-fm', singularity.__version__)
assert singularity.__version__ != '0.0.0+unknown', 'package metadata missing'
")
"$CLI" --help > /dev/null
echo "    base install OK"

echo "==> Installing with [all] extras"
WHEEL="$(ls dist/*.whl | head -1)"
uv pip install --python "$PY" --quiet "singularity-fm[all] @ ${ROOT}/${WHEEL}"

echo "==> Smoke-test: optional surfaces"
(cd /tmp && "$PY" -c "
import singularity
print('TaskRunner ', singularity.TaskRunner.__name__)
print('BaseScript ', singularity.BaseScript.__name__)
print('JWTBearer  ', singularity.JWTBearer.__name__)
")
echo "    extras OK"

echo
echo "Verification passed."
