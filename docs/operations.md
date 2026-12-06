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

Jobs are recorded in `data/metadata/jobs.sqlite`. Stored errors drop key and token query parameters.

## Refresh

`POST /api/v1/data/refresh` is not implemented; see the Task 9 status in `docs/progress.md`. Refresh by rerunning ingest, build and forecast. Each step is incremental and idempotent: an unchanged source is answered 304 and its stored copy is reused after re-hashing.

## Backups

`data/raw/` and `data/metadata/` are the record. `data/processed/` can be rebuilt from them. Nothing under `data/` is committed to Git.
