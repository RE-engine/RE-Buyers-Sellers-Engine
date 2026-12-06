#!/usr/bin/env bash
# Measure PRD performance targets on this machine against the current snapshot:
# API latency and serving memory (scripts/benchmark.py) and browser dashboard/map load times (Playwright).
#   bash scripts/benchmark.sh [--runs 20]
set -euo pipefail
cd "$(dirname "$0")/.."
echo "# $(uname -mrs); $(sysctl -n machdep.cpu.brand_string 2>/dev/null || true); $(uv run python -V); node $(node -v)"
uv run python scripts/benchmark.py "$@"
npm --prefix frontend run --silent build >/dev/null
E2E_PERF=1 npm --prefix frontend run test:e2e -- perf.spec.ts
