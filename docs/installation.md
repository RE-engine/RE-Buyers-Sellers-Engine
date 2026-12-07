# Installation and local startup

Everything runs on one machine, bound to loopback. No account, key or paid service is needed.

## Requirements

| Tool | Version | Where it is pinned |
|---|---|---|
| uv | 0.13 or later | — |
| Python | 3.12 (3.13 and 3.14 also supported) | `.python-version`; uv installs it if missing. `requires-python = ">=3.12,<3.15"` |
| Node.js | 22.22.2 LTS (24 also supported) | `frontend/.nvmrc` (`nvm use` in `frontend/`); `engines` `>=22.22.2 <25` |
| Chrome | any current | Only for the Playwright journey. Elsewhere set `PW_CHANNEL=chromium` and run `npx playwright install chromium`. |
| Disk | about 2.5 GB | 2.1 GB raw downloads (0.67 GB of it the national HMDA file), a 14 MB HMDA extract cache, about 100 MB processed per snapshot and transform version (forecasts and segments included) |
| Memory | 4 GB | The build and the forecast run peak near 1.6 GB; the API serves in about 160–250 MB |

## Install

```sh
uv sync --frozen                        # Python 3.12 environment from uv.lock
npm --prefix frontend ci                # frontend dependencies from package-lock.json
```

## Get data (first run only)

```sh
uv run python scripts/ingest.py                 # downloads public files, validates them, promotes a snapshot
uv run python -m pipelines.build                # builds processed Parquet for the current snapshot (~145 s; ~76 s once the HMDA extract is cached)
uv run python -m backend.app.forecasting.run    # optional: experimental forecasts and backtests (~25 s)
uv run python -m backend.app.analytics.segments # optional: market segments and peers (~4 s)
```

`scripts/ingest.py --list` shows what will be downloaded. A failed or partial download never replaces the current snapshot.

**If the network allows only some data providers.** HMDA filtered extracts redirect from `ffiec.cfpb.gov` to `files.ffiec.cfpb.gov`, which also hosts the national file. FHFA uses `www.fhfa.gov` and BLS uses `api.bls.gov`. If a proxy blocks any of these destinations, you can start with a Census and IRS snapshot, then add the other sources once access is available:

```sh
uv run python scripts/ingest.py --source geography --source population_estimates --source irs_soi_migration
uv run python scripts/ingest.py --prefix acs1_2025 --prefix acs5_2024
uv run python -m pipelines.build
uv run python -m backend.app.analytics.segments
uv run python -m backend.app.forecasting.run --target population_growth
```

The ACS 5-year release supplies the comparable housing measures needed for segments and peers. Population backtests need multiple Population Estimates vintages. Add `--source hmda`, `--source fhfa_hpi`, and `--source bls_laus` in separate ingestion runs as each becomes reachable, then rebuild and rerun the analytics on the new snapshot. National county and metro employment coverage still requires a [BLS API key](bls-api-key.md).

**If BLS refuses the first ingest.** Without `BLS_API_KEY`, BLS allows 25 requests a day per address and one LAUS download uses 10. If that quota is already used (another checkout on the same network, or a second ingest the same day), the BLS batches are quarantined with `BLS limited the request` and, because a snapshot is promoted only when every selected release validates, the first ingest promotes nothing. Ingest the other sources now and add BLS on a later day; the second run promotes on top of the first:

```sh
uv run python scripts/ingest.py --source acs --source fhfa_hpi --source geography --source hmda \
    --source irs_soi_migration --source population_estimates
uv run python scripts/ingest.py --source bls_laus      # the next day, or with BLS_API_KEY set
```

**Upgrading an existing install.** When a release raises the transform version (version 2, 2026-12-06, adds metro FHFA indexes derived from metropolitan divisions), the API looks for `data/processed/<snapshot>/v<T>/` and reports the snapshot as not built until it exists. Run the build, forecast and segment commands above again; no download is needed. The earlier `v1/` directory is left as it was and can be deleted to save about 75 MB.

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

## Supported runtimes

The pinned versions are what development, `validate.sh` and the benchmarks use. The newer versions run the same checks in CI (`.github/workflows/ci.yml` matrix) and were verified locally on 2026-12-06.

| Runtime | Version | Checks that passed |
|---|---|---|
| Python | 3.12.x (pinned) | Full `validate.sh --audit` |
| Python | 3.13.18 | 234 backend tests (2026-12-06, at `de6774d`; `uv run --python 3.13 pytest -q`) |
| Python | 3.14.0 | 234 backend tests (2026-12-06, at `de6774d`) |
| Node.js | 22.22.2 (pinned) | Full `validate.sh --audit` |
| Node.js | 24.14.1 | `npm ci`, typecheck, unit tests, static build |

Python 3.15 and Node 25 are outside the declared ranges until they are tested. Package versions are the same for every Python version: `uv.lock` resolves one set.

Clean-environment check with a full re-download (2026-12-06, commit bf8b4e4): a fresh clone with empty uv and npm caches and a new data directory. `uv sync --frozen` took 4 s and `npm --prefix frontend ci` 24 s. The first `scripts/ingest.py` downloaded and validated 236 of 245 releases in 405 s, but BLS refused 9 of its 10 batches because the keyless daily quota had already been used from this address, so nothing was promoted (as designed). Ingesting the other sources (59 s, reusing the downloaded files), then the build (152 s, 1.31 GB peak, extraction uncached), forecasts (26 s) and segments (5 s) succeeded. `validate.sh --audit` then passed every step except one: 214 backend tests, 22 unit tests, the route sweep and both audits passed. The browser journey's BLS assertion failed for lack of BLS data, so the 9 later tests in that file did not run; on the main data directory, with BLS, all 49 passed the same day.

Clean-environment check after the intelligence merge (2026-12-05, commit 95e35e9): a fresh clone with empty uv and npm caches, `uv sync --frozen`, `npm --prefix frontend ci` and `RE_DATA_DIR=<existing data> bash scripts/validate.sh --audit` passed every step in 114 s: 204 backend tests, 21 unit tests, and 49 browser tests passed with 1 skipped. Both audits found no known vulnerabilities.

Earlier clean-environment check (2026-12-05, commit 4eb8920): a fresh `git clone` with empty uv and npm caches, followed by `uv sync --frozen`, `npm --prefix frontend ci` and `bash scripts/validate.sh --audit` against the existing data directory, finished in 91 s with every step passing. That covered 158 backend tests (174 since then), 16 unit tests, and 36 browser-journey tests passed with 1 skipped. Both audits reported no known vulnerabilities.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `RE_DATA_DIR` | `data/` | Data directory |
| `RE_HOST`, `RE_PORT` | `127.0.0.1`, `8000` | Bind address. A non-loopback host exposes the app; decision 0001 §8 requires approval first. |
| `RE_ALLOWED_HOSTS` | loopback names | Accepted `Host` headers, which guard against DNS rebinding |
| `RE_DUCKDB_THREADS` | `2` | DuckDB threads per open snapshot |
| `RE_UI_DIR` | `frontend/out` | Built UI served at `/`; the API runs alone if it is absent |
| `RE_API_URL` | `http://127.0.0.1:8000` | API address for `next dev` |
| `BLS_API_KEY` | unset | Optional free BLS key; extends LAUS to every county and metro. Owner registration required: [bls-api-key.md](bls-api-key.md) |
| `RE_RESEARCH_PREVIEW` | unset | `1` lets the operator review the corporate expansion module locally. Without it those routes answer 403 `owner_approval_pending` (decision 0004 P1, D5) |
