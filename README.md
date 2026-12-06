# RE-Buyers-Sellers-Engine

A local application for aggregate residential real estate demographic research, built on free public data from Census ACS and PEP, IRS SOI migration, FHFA HPI, HMDA and OMB/Census geography.

**It is not for** individual seller targeting, lending eligibility, underwriting or appraisal.

## Project baseline

- [Original PRD](docs/prd/Real_Estate_Demographic_Intelligence_PRD.md): supplied baseline, unchanged.
- [Baseline review](docs/reviews/2026-11-30-baseline-review.md) and [work plan](docs/superpowers/plans/2026-11-30-demographic-intelligence.md).
- Decisions: [0001 release scope](docs/decisions/0001-release-scope.md) (owner gates open) and [0002 data infrastructure](docs/decisions/0002-data-infrastructure.md).
- [Progress and audit](docs/progress.md): status by milestone, benchmarks, security review and open owner decisions.

## Quick start

```sh
uv sync                                          # Python >= 3.12, locked by uv.lock
uv run pytest -q                                 # synthetic-fixture tests, no network
uv run python scripts/ingest.py                  # download, validate, promote a snapshot (~1.6 GB raw)
uv run python -m pipelines.build                 # processed Parquet for the current snapshot (~70 s, ~1.4 GB peak)
uv run python -m backend.app.forecasting.run     # walk-forward evaluation + experimental forecasts (~16 s)
uv run python -m backend.app.main                # API on http://127.0.0.1:8000/api/v1/docs
uv run python scripts/benchmark.py               # per-route latency and peak RSS
```

**Configuration.**
- `RE_DATA_DIR` sets the data directory.
- `RE_HOST` and `RE_PORT` set the bind address; the default is loopback only.
- `RE_ALLOWED_HOSTS` sets the accepted Host headers.
- `RE_DUCKDB_THREADS` sets DuckDB threads per open snapshot; the default is 2.

**Data and snapshots.**
- Everything under `data/` is git-ignored.
- Raw downloads are content-addressed and immutable.
- A snapshot is promoted atomically only when every release in it validates.
- Each processed snapshot is written to `data/processed/<snapshot>/v1/`.

## What exists

| Area | Where | Notes |
|---|---|---|
| Ingestion and snapshots | `scripts/ingest.py`, `pipelines/common/` | Conditional requests, hash and schema validation, quarantine, atomic incremental promotion, point-in-time availability |
| Geography | `pipelines/geography/` | Type + GEOID + vintage keys; OMB 2023 metros; series-break detection; approval-gated crosswalks; local GeoJSON boundaries |
| Transforms | `pipelines/{census,irs,fhfa,hmda}/`, `pipelines/build.py` | About 4.16M observations with MOE, quality flags, missing reasons and lineage |
| Read API | `backend/app/api/` | Search, profiles, observations, comparisons, migration, signals, rankings, coverage, CSV export, boundaries, snapshots and releases, forecasts and evaluations |
| Forecasting | `backend/app/forecasting/` | Property-value change at 1–3 quarters (under 12 months); population growth at 1–5 years. See [evaluation](docs/research/model-evaluation.md). Experimental; not approved. |
| Corporate expansion | `backend/app/intelligence/`, [spec](docs/specs/international-corporate-expansion.md) | Contracts, lifecycle and event-study harness; no approved event source |
| School districts | [spec](docs/specs/school-district-migration.md) | ACS district profiles and rankings live; change over time, enrollment and attendance zones blocked |

There is no UI yet (plan Task 7).
