# Operations

## Data lifecycle

1. **Ingest.** `scripts/ingest.py` downloads the selected catalog releases and validates them (hash, header, archive members).
   - It promotes a new snapshot on top of `CURRENT` only when every selected release is valid.
   - Exit codes: 0 promoted; 1 a release failed (the current snapshot is unchanged); 2 another ingest is running or nothing was selected.
2. **Build.** `python -m pipelines.build [--snapshot ID]` writes `data/processed/<snapshot>/v1/` atomically. An interrupted build leaves no partial output.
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
- **BLS key.** With `BLS_API_KEY` set, the BLS catalog covers every county and metro (about 300 requests, inside the keyed limit of 500 a day). The key is sent in the request body only and never written to manifests, raw files or job records.

## Backups

`data/raw/` and `data/metadata/` are the record. `data/processed/` can be rebuilt from them. Nothing under `data/` is committed to Git.
