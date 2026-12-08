#!/usr/bin/env bash
# Run every release check and exit non-zero if any failed; each step's result is reported.
#   bash scripts/validate.sh [--no-e2e] [--audit]
# --no-e2e skips the real-data route sweep and the Playwright journey (they need a built snapshot under data/; the
# journey also needs Chrome or PW_CHANNEL=chromium).
# --audit adds dependency vulnerability scans (network access to PyPI/OSV and the npm registry).
set -uo pipefail
cd "$(dirname "$0")/.."
E2E=1 AUDIT=0
for a in "$@"; do
  case "$a" in --no-e2e) E2E=0 ;; --audit) AUDIT=1 ;; *) echo "unknown option $a" >&2; exit 2 ;; esac
done

failed=()
step() {  # name, command...
  local name="$1"; shift
  echo "==> $name"
  if "$@"; then echo "    ok: $name"; else echo "    FAILED: $name" >&2; failed+=("$name"); fi
}

step "lockfile matches pyproject" uv lock --check
step "python environment" uv sync --frozen --quiet
step "lint" uv run ruff check .
step "backend tests" uv run pytest -q
step "frontend install" npm --prefix frontend ci --no-fund --no-audit --silent
step "typecheck" npm --prefix frontend run --silent typecheck
step "frontend unit tests" npm --prefix frontend test -- --run
step "frontend build" npm --prefix frontend run --silent build
if [ "$E2E" = 1 ]; then
  if uv run python -c "import sys; from backend.app.services.store import Store; from pathlib import Path; \
import os; s=Store(Path(os.environ.get('RE_DATA_DIR', 'data')).resolve()); s.get(); sys.exit(0)" 2>/dev/null; then
    step "route sweep (real snapshot)" uv run python scripts/sweep.py
    step "end-to-end journey (real snapshot)" npm --prefix frontend run test:e2e
  else
    echo "==> end-to-end journey skipped: no built snapshot under ${RE_DATA_DIR:-data/} (run ingest and build, or pass --no-e2e)"
    failed+=("end-to-end journey (no data)")
  fi
fi
if [ "$AUDIT" = 1 ]; then
  req="$(mktemp)"
  uv export --frozen --no-hashes --no-emit-project --quiet > "$req"
  step "python dependency audit" uvx pip-audit --disable-pip --no-deps -r "$req"
  rm -f "$req"
  step "npm dependency audit" npm --prefix frontend audit --audit-level=low
fi

echo
if [ ${#failed[@]} -eq 0 ]; then echo "validate: all checks passed"; exit 0; fi
printf 'validate: %d failed:\n' "${#failed[@]}"; printf '  - %s\n' "${failed[@]}"; exit 1
