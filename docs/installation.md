# Installation and local startup

Everything runs on one machine, bound to loopback. No account, key or paid service is needed.

## Requirements

| Tool | Version | Where it is pinned |
|---|---|---|
| uv | 0.13 or later | — |
| Python | 3.12 | `.python-version`; uv installs it if missing |
| Node.js | 22.22.2 (LTS) | `frontend/.nvmrc` (`nvm use` in `frontend/`) |
| Chrome | any current | Only for the Playwright journey. Elsewhere set `PW_CHANNEL=chromium` and run `npx playwright install chromium`. |
| Disk | about 2 GB | 1.6 GB raw downloads plus 26 MB processed per snapshot |
| Memory | 4 GB | The build peaks near 1.4 GB; the API serves in about 160–250 MB |

## Install

```sh
uv sync --frozen                        # Python 3.12 environment from uv.lock
npm --prefix frontend ci                # frontend dependencies from package-lock.json
```

## Get data (first run only)

```sh
uv run python scripts/ingest.py                 # downloads public files, validates them, promotes a snapshot
uv run python -m pipelines.build                # builds processed Parquet for the current snapshot (~70 s)
uv run python -m backend.app.forecasting.run    # optional: experimental forecasts and backtests (~16 s)
```

`scripts/ingest.py --list` shows what will be downloaded. A failed or partial download never replaces the current snapshot.

## Start

```sh
bash scripts/dev.sh            # builds the UI and serves UI + API at http://127.0.0.1:8000/
bash scripts/dev.sh --watch    # API on :8000, UI with hot reload at http://127.0.0.1:3000/
```

Both modes wait for the health check and stop every process on Ctrl-C. API documentation is at `/api/v1/docs`.

Without data, the UI opens and shows `no_snapshot` or `not_built`, with the command to run next.

## Check

```sh
bash scripts/validate.sh            # lockfile, backend tests, typecheck, unit tests, build, browser journey
bash scripts/validate.sh --audit    # also pip-audit and npm audit (needs network)
bash scripts/benchmark.sh           # API latency, serving memory, page and map load times
```

`validate.sh` reports every step and exits 1 if any step failed. The browser journey needs a built snapshot; pass `--no-e2e` without one.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `RE_DATA_DIR` | `data/` | Data directory |
| `RE_HOST`, `RE_PORT` | `127.0.0.1`, `8000` | Bind address. A non-loopback host exposes the app; decision 0001 §8 requires approval first. |
| `RE_ALLOWED_HOSTS` | loopback names | Accepted `Host` headers, which guard against DNS rebinding |
| `RE_DUCKDB_THREADS` | `2` | DuckDB threads per open snapshot |
| `RE_UI_DIR` | `frontend/out` | Built UI served at `/`; the API runs alone if it is absent |
| `RE_API_URL` | `http://127.0.0.1:8000` | API address for `next dev` |
