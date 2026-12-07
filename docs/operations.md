# Operations

## Data lifecycle

1. **Ingest.** `scripts/ingest.py` downloads the selected catalog releases and validates them (hash, header, archive members).
   - It promotes a new snapshot on top of `CURRENT` only when every selected release is valid.
   - Exit codes: 0 promoted; 1 a release failed (the current snapshot is unchanged); 2 another ingest is running or nothing was selected.
2. **Build.** `python -m pipelines.build [--snapshot ID]` writes `data/processed/<snapshot>/v<T>/` atomically (T is `TRANSFORM_VERSION`, now 7: a transform change writes a new directory and never rewrites an earlier build). An interrupted build leaves no partial output.
3. **Forecast.** `python -m backend.app.forecasting.run` adds `forecasts.parquet` and `forecast_evaluations.parquet` to the processed snapshot. Every published forecast ends less than 12 months after its origin period and its data date (checked at run time). `--target population_growth` runs the research-only population evaluation into `research_*` files, which the API does not serve.
4. **Serve.** The API reads `CURRENT` on every request.
   - A promoted but unbuilt snapshot is reported as `not_built` (HTTP 409) instead of serving stale data.
   - Earlier snapshots stay readable with `?snapshot_id=`.

## Health and failures

| Symptom | Meaning | Action |
|---|---|---|
| `data_status: no_snapshot` | Nothing has been promoted yet | Run ingest, then build |
| `data_status: not_built` | `CURRENT` points to an unbuilt snapshot | Run `python -m pipelines.build` |
| `data_status: invalid` | The processed Parquet could not be read | Rebuild with `--force` |
| Ingest exit 1 with `schema drift` | The source changed its layout | Inspect the quarantined file under `data/raw/`; update the catalog or parser |
| Ingest exit 1 with `artifact hash differs` | A stored raw file was modified | Restore it, or delete it and its manifest, then re-ingest |
| Ingest exit 2 | Another ingest holds `data/.ingest.lock` | Wait for it; the lock is released when the process exits |
| BLS release quarantined with `BLS limited the request` | The anonymous daily limit (25 requests) or the series/year limit was hit | Wait a day, or set `BLS_API_KEY`; the current snapshot is unchanged |

Jobs are recorded in `data/metadata/jobs.sqlite`. Stored errors drop key and token query parameters.

## Freshness

`GET /api/v1/data/freshness` lists, per source, the newest period and download in the current snapshot. It flags
`stale_period` (the publisher has most likely released a newer period), `refresh_overdue` (not downloaded within
the interval) and `missing`. The thresholds are in `configs/freshness.yaml` (proposed). PMMS is refreshed with FHFA
and BLS (`configs/refresh.yaml`). BPS (annual and monthly county files) and QCEW (annual and quarterly) are refreshed on demand:
`uv run python scripts/ingest.py --source building_permits --source bls_qcew`, then build. Their catalog ranges are
explicit (`monthly.through`, `quarterly.through` in `configs/catalog.yaml`). Advance them when the publisher posts a
new month (about 25 days after it ends) or quarter (about 5 months), because a listed period that is not yet posted
fails the whole batch. A month the server refuses is listed under `exclude` (2015-04 is excluded).

## Refresh

`scripts/refresh.py` runs ingest, build and forecast as one step under the ingest lock. Exit codes: 0 succeeded (including nothing new), 1 failed, 2 another ingest or refresh is running.

- **Policy.** `configs/refresh.yaml` lists the sources and `min_interval_hours`. A release downloaded more recently than that is not fetched again. This protects quotas: anonymous BLS API use allows 25 requests a day, and one LAUS refresh uses 10. Use `--source X` to refresh another source and `--force` to ignore the interval.
- **Idempotent.** Snapshot ids are content-addressed. An unchanged payload promotes nothing new, and a built snapshot is not rebuilt or re-forecast. GET sources are asked with If-Modified-Since.
- **Failures.** If any fetched release fails or is quarantined, `CURRENT` is unchanged. If the build or forecast fails after promotion, the job fails and `/health` reports `not_built` until a rerun succeeds.
- **Dry run.** `uv run python scripts/ingest.py --source X --dry-run` lists, for each selected release, the manifest
  already held and what a real run would do (`download`, `conditional_get`, `download_and_compare_hash`,
  `post_and_compare_hash`). It reads local metadata only: no network, no lock, no writes.
- **Retries and checkpoints.** Each download retries 3 times with exponential backoff (client errors are not retried).
  Payloads are content-addressed, so a rerun after a failure re-checks held files conditionally instead of fetching
  them again.
- **Rollback.** `uv run python scripts/rollback.py --list` shows every snapshot and whether it is built;
  `scripts/rollback.py snap-…` re-verifies that snapshot's artifacts (hash and validation report) and only then points
  `CURRENT` at it. Nothing is deleted, so rolling forward works the same way. Rebuild it first if it is not built.
- **Schedule.** A daily cron entry is enough: `15 6 * * * cd /path/to/repo && uv run python scripts/refresh.py >> data/metadata/refresh.log 2>&1`.
- **API.** Set `RE_ADMIN_TOKEN` to a long random value to enable the operator endpoints. Without it they answer 404.
  - `POST /api/v1/data/refresh` with `Authorization: Bearer <token>` and an optional body `{"sources": ["bls_laus"]}` starts a background job. It answers 202 with `job_id`, or 409 while a refresh or a CLI ingest runs.
  - `GET /api/v1/jobs/{id}` with the same header returns the job's status, snapshots and sanitized error.
  - The token is compared in constant time. The API binds to loopback by default; do not expose these endpoints without TLS.
- **BLS key.** With `BLS_API_KEY` set, the BLS catalog covers every county and metro (294 requests, inside the keyed limit of 500 a day, spaced at least 0.25 s apart). The key is sent in the request body only and never written to manifests, raw files or job records. Registration and setup: [bls-api-key.md](bls-api-key.md).

## HMDA national files

The nationwide HMDA file for a year is one pinned ZIP listed under `hmda.national` in `configs/catalog.yaml`. Only 2024 is listed (the One Year dataset, 666 MB compressed and 4.6 GB uncompressed).

- **Ingest.** `uv run python scripts/ingest.py --release lar_2024_national_one_year`, then `uv run python -m pipelines.build`, `uv run python -m backend.app.forecasting.run` and `uv run python -m backend.app.analytics.segments`. The download took 111 s on a home connection.
- **Validation at ingest.** The ZIP must hold exactly the named member, and every byte's CRC is checked (about 3 s). The header must have every required column, and the first 2,000 rows must be from the stated year with a full set of fields.
- **Extraction at build.** One streaming pass (about 70 s, 380 MB peak) keeps only eligible loans and the fields the metrics use, in `data/cache/hmda/<sha256 prefix>-x<version>.parquet` (14 MB). Later builds reuse it in about 5 s. The following stop the build and leave no cache file:
  - a row with the wrong field count;
  - a row from another year;
  - an unparsable loan amount.
- **Reconciliation.** `build.json` → `transforms.hmda.national.<year>.reconciliation` compares the national aggregates with that year's Data Browser county extracts, field by field. For 2024 the six Texas sample counties match exactly. Legacy Hartford County (09003) is absent from the national file because 2024 HMDA uses Connecticut planning regions.
- **Adding a year.** Check the publisher's file listing for the pinned URL. Read the ZIP's central directory with a ranged request to get the member name. Compare its header with `READ_COLUMNS`: a renamed column needs an entry in `ALIASES` (`pipelines/hmda/national.py`), never a silent rename. Then confirm that the reconciliation matches on the sample counties before relying on it.
- **Disk.** Keep the raw ZIP: raw artifacts are immutable and content-addressed. The cache can be deleted at any time and is rebuilt from the ZIP.

## Nationwide small-area store

- **Build.** After the core tables, the build writes `small_area/geo_type=<type>/data.parquet` (tracts, block groups,
  ZCTAs, places, county subdivisions, micro areas, USPS ZIP/ZIP3, permit offices), `small_area_*.parquet` and
  `coverage_registry.parquet` into the same versioned directory. `RE_SKIP_SMALL_AREA=1` skips it (the API then answers
  `409 small_area_not_built`). Inputs are the held ACS 5-year files, FHFA developmental indexes, FHFA UAD, Gazetteer,
  relationship files and BPS permit-office files; nothing is downloaded at build time.
- **Temporary storage.** Staging files are gzip-compressed, DuckDB works from an on-disk database, sorts run one
  chunk at a time, and every build connection's spill is capped at `SPILL_CAP` (`pipelines/common/sql.py`, 4 GB). A
  build that would need more fails with `Out of Memory Error ... (x GiB/x GiB used)` and leaves nothing behind; raise
  the cap only with the free-space floor in mind ([storage ledger](nationwide/storage.md)).
- **Refresh.** FHFA's developmental ZIP and tract indexes are annual: `configs/refresh.yaml` gives the
  `fhfa_hpi/hpi_zip` and `fhfa_hpi/hpi_tract` prefixes a 720-hour interval, so the quarterly FHFA refresh does not
  re-check them each run. UAD (`fhfa_uad`, annual) and the BPS permit-office files (`building_permits.place`,
  `annual_years`) are refreshed on demand: add the new year to the catalog, then
  `uv run python scripts/ingest.py --source fhfa_uad` (permit offices: `--release ne2025a --release mw2025a
  --release so2025a --release we2025a`) and build.
- **Coverage.** `GET /api/v1/coverage/registry` is measured at build time; check `missing_states` and
  `coverage_share` after each build before announcing a new type or metric.

## Backups and recovery

`data/raw/` and `data/metadata/` are the record: source files, manifests, validation reports, snapshots, `CURRENT`, the
forecast ledger and the job database. `data/processed/` and `data/cache/` are rebuilt from them. Nothing under `data/`
is committed to Git.

- **Back up:** `uv run python scripts/backup.py create --out /backups/re-$(date +%F).tar`. This is an uncompressed tar
  of the record (about 2.4 GB now). It refuses to run while an ingest or refresh holds the lock (an `flock` on
  `data/.ingest.lock`; the file itself stays after each refresh), holds that lock itself so no promotion happens
  mid-archive, and the file appears only when complete. Keep at least one copy off the machine. The forecast ledger cannot be regenerated: its value is that it
  records forecasts as issued.
- **Check integrity:** `uv run python scripts/backup.py verify`.
  - It re-hashes every raw file against its manifests and snapshot entries, checks `CURRENT`, and checks the ledger
    hashes. Exit 1 lists the problems.
  - It takes about 2 s here. Run it before a backup and after a restore.
- **Restore:**
  1. Extract into an empty data directory: `mkdir new && tar -xf re-….tar -C new`.
  2. Run `RE_DATA_DIR=new uv run python scripts/backup.py verify`.
  3. Rebuild, in order: `python -m pipelines.build`, `python -m backend.app.forecasting.run`,
     `python -m backend.app.analytics.segments`. A build is deterministic for a snapshot and `TRANSFORM_VERSION`.
  4. Point the server at it with `RE_DATA_DIR`.
- **Lost processed data:** rerun the three build steps. Nothing is lost.
- **Lost raw files:** `verify` names them. Re-ingesting fetches today's payload, which may differ from the lost
  bytes. If it does, a new snapshot is promoted and earlier snapshots that cited the lost file can no longer be
  rebuilt. Restore from backup instead where possible.

## Running the server

- **Bind:** loopback by default (`RE_HOST=127.0.0.1`, `RE_PORT=8000`). To expose it, put it behind a TLS reverse proxy
  and set:
  - `RE_HOST`;
  - `RE_ALLOWED_HOSTS` (comma-separated host names; otherwise every request with another `Host` header gets 400);
  - `RE_RATE_LIMIT_PER_MINUTE` (per client address, API routes only; 0 = off). Behind a proxy, every request comes
    from the proxy's address, so limit at the proxy or run uvicorn with `--proxy-headers` from a trusted proxy.
- **Operator endpoints:** off unless `RE_ADMIN_TOKEN` is set (see Refresh).
- **Logs:** one JSON line per API request on stderr (logger `re.access`) with the request ID, method, path, status
  and duration. No client address, query string or body is logged.
  - Unhandled errors are logged with their traceback under `re.error`. The client gets only the code
    `internal_error` and the request ID.
  - Set the level with `RE_LOG_LEVEL` (default INFO).
  - Clients may send `X-Request-ID` (letters, digits, `._-`, up to 64 characters); otherwise one is generated. It is
    returned in the response either way.
- **Caching:** API JSON responses carry a weak `ETag` and `Cache-Control: no-cache`, so clients revalidate and get
  `304 Not Modified` while the snapshot is unchanged. Errors, `/health` and operator routes are `no-store`.
- **Licensing:** see [licensing.md](licensing.md). Restricted sources (Realtor.com) stay disabled until owner
  decision 18.
