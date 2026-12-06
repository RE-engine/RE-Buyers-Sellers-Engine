#!/usr/bin/env bash
# Start the app locally on loopback.
#   bash scripts/dev.sh           build the UI, then serve UI + API on http://127.0.0.1:${RE_PORT:-8000}
#   bash scripts/dev.sh --watch   API on :8000 plus `next dev` with hot reload on http://127.0.0.1:3000
# Needs uv and Node >= 22.22.2 (frontend/.nvmrc). Data: scripts/ingest.py then pipelines.build (see README).
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${RE_PORT:-8000}"
command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/" >&2; exit 1; }
command -v npm >/dev/null || { echo "Node.js/npm is required (version in frontend/.nvmrc)" >&2; exit 1; }

uv sync --frozen --quiet
[ -d frontend/node_modules ] || npm --prefix frontend ci --no-fund --no-audit

pids=()
cleanup() { for p in "${pids[@]}"; do kill "$p" 2>/dev/null || true; done; }
trap cleanup EXIT INT TERM

wait_ready() {  # url, name
  for _ in $(seq 1 120); do
    if curl -sf "$1" >/dev/null; then return 0; fi
    for p in "${pids[@]}"; do kill -0 "$p" 2>/dev/null || { echo "$2 exited during startup" >&2; exit 1; }; done
    sleep 0.5
  done
  echo "$2 did not become ready at $1" >&2; exit 1
}

if [ "${1:-}" = "--watch" ]; then
  RE_PORT="$PORT" uv run python -m backend.app.main & pids+=($!)
  wait_ready "http://127.0.0.1:$PORT/api/v1/health" "API"
  RE_API_URL="http://127.0.0.1:$PORT" npm --prefix frontend run dev & pids+=($!)
  wait_ready "http://127.0.0.1:3000/" "UI dev server"
  echo "UI (hot reload): http://127.0.0.1:3000   API docs: http://127.0.0.1:$PORT/api/v1/docs"
else
  npm --prefix frontend run build >/dev/null
  RE_PORT="$PORT" uv run python -m backend.app.main & pids+=($!)
  wait_ready "http://127.0.0.1:$PORT/api/v1/health" "API"
  echo "App: http://127.0.0.1:$PORT/   API docs: http://127.0.0.1:$PORT/api/v1/docs"
fi
curl -s "http://127.0.0.1:$PORT/api/v1/health"; echo
wait
