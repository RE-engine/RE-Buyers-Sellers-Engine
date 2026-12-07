# Operations

## Data lifecycle

1. **Ingest.** `scripts/ingest.py` downloads the selected catalog releases and validates them (hash, header, archive members).
   - It promotes a new snapshot on top of `CURRENT` only when every selected release is valid.
   - Exit codes: 0 promoted; 1 a release failed (the current snapshot is unchanged); 2 another ingest is running or nothing was selected.
2. **Build.** `python -m pipelines.build [--snapshot ID]` writes `data/processed/<snapshot>/v<T>/` atomically (T is `TRANSFORM_VERSION`, now 2: a transform change writes a new directory and never rewrites an earlier build). An interrupted build leaves no partial output.
3. **Forecast.** `python -m backend.app.forecasting.run` adds `forecasts.parquet` and `forecast_evaluations.parquet` to the processed snapshot.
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
and BLS (`configs/refresh.yaml`). BPS and QCEW are annual and are refreshed on demand:
`uv run python scripts/ingest.py --source building_permits --source bls_qcew`, then build.

## Refresh

`scripts/refresh.py` runs ingest, build and forecast as one step under the ingest lock. Exit codes: 0 succeeded (including nothing new), 1 failed, 2 another ingest or refresh is running.

- **Policy.** `configs/refresh.yaml` lists the sources and `min_interval_hours`. A release downloaded more recently than that is not fetched again. This protects quotas: anonymous BLS API use allows 25 requests a day, and one LAUS refresh uses 10. Use `--source X` to refresh another source and `--force` to ignore the interval.
- **Idempotent.** Snapshot ids are content-addressed. An unchanged payload promotes nothing new, and a built snapshot is not rebuilt or re-forecast. GET sources are asked with If-Modified-Since.
- **Failures.** If any fetched release fails or is quarantined, `CURRENT` is unchanged. If the build or forecast fails after promotion, the job fails and `/health` reports `not_built` until a rerun succeeds.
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

## Backups

`data/raw/` and `data/metadata/` are the record. `data/processed/` can be rebuilt from them. Nothing under `data/` is committed to Git.
