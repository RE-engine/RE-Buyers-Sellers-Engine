# Architecture

One machine, loopback only, $0 of paid services. Everything is aggregate public data. Updated 2026-12-05 after the intelligence modules were merged (merges `d121174` and `829afbf`).

```
public sources ──► ingest (scripts/ingest.py, pipelines/common)          configs/catalog.yaml
                    hash, schema and payload validation → quarantine      configs/geography_changes.yaml
                    content-addressed raw files + manifests               configs/intelligence/*
                    atomic snapshot promotion (CURRENT)
                         │
                         ▼
                 build (pipelines/build.py)                                one snapshot → data/processed/<snap>/v5/
                    transforms: census/acs, census/pep, irs, fhfa, hmda (county + national), bls,
                                census/bps, bls/qcew, freddie/pmms, realtor/inventory (approval-gated)
                    geography: names, OMB 2023 metros, series breaks (code changes + Census change list), boundaries
                    school districts: NCES crosswalk/enrollment (only from approved releases; none yet)
                         │  observations.parquet (+ observations_by_metric), geographies, metro_members, series_breaks, boundaries/, build.json
                         ▼
     forecasting.run ─► forecasts, evaluations, backtests (+ immutable hash-verified ledger in data/metadata)
     analytics.segments ► segments.parquet (k-means, peers, robustness)
                         │
                         ▼
                 FastAPI (backend/app)  ── DuckDB views over the snapshot's Parquet, one connection per snapshot
                    /api/v1 core routers: v1, forecasts, scenarios, segments, reports, admin
                    /api/v1/intelligence/expansion       (research gate: 403 unless RE_RESEARCH_PREVIEW=1)
                    /api/v1/intelligence/school-districts
                    /api/v1/indices*, /geographies/{type}/{id}/indices   (experimental market indices)
                    /api/v1/data/freshness                                (per-source freshness monitor)
                    /api/v1/data/quality                                  (per-series quality states, gates)
                    /api/v1/screen, /screen.csv                           (multi-indicator threshold screens)
                    /api/v1/analytics/{distribution,relationship}         (descriptive statistics, n ≥ 30)
                    /api/v1/geographies/{type}/{id}/risk                  (FHFA drawdown history)
                    /api/v1/calculators/{rent-vs-buy,seller-proceeds}     (user assumptions only; no data read)
                         │  Envelope{snapshot_id, available_as_of, excluded_undated_releases (as-of only),
                         │           attribution, data, page, notes}
                         ▼
                 Next.js static export (frontend/) served by the API at /
                    pages: overview, explore (profile), map, compare, rankings, segments, forecasts, scenarios,
                           expansion (research), school districts, data
```

## Layers and their rules

| Layer | Where | Rules it enforces |
|---|---|---|
| Ingestion | `pipelines/common/`, `scripts/ingest.py`, `scripts/refresh.py` | HTTPS only; sha256 and schema checks; a failed release quarantines the whole batch; promotion is atomic; keys come from the environment only (`BLS_API_KEY`) and are never stored; API requests are spaced |
| Build | `pipelines/build.py` and the per-source transforms | Every value is an `ObservationWriter` row with unit, MOE, flags and a missing reason; nulls are never zeros; duplicate keys fail the build; the output directory is replaced atomically |
| Geography | `pipelines/geography/`, `configs/geography_changes.yaml` | Keys are type + GEOID + vintage; growth never crosses a code change; code-preserving boundary changes come from the Census list |
| Point in time | `available_from` / `first_available_from` on every row | `as_of` hides anything not yet available, including releases with unknown dates; forecasts are withheld before their data date; the expansion event study limits both events and outcomes |
| Forecasting | `backend/app/forecasting/` | Property value at 1–3 quarters only (under 12 months); walk-forward validation; significance-gated status; experimental labels; immutable ledger |
| API | `backend/app/api/` | Bound parameters; regex-checked ids; opaque errors; Host allow-list; CSP for UI pages; the only mutation route needs `RE_ADMIN_TOKEN` |
| UI | `frontend/` | Static export; no external tiles; axe WCAG 2.1 A/AA and 320 px reflow tested on real data |

## Intelligence modules (merged from `alex/agy-intelligence`)

| Module | Code | State |
|---|---|---|
| Corporate expansion | `backend/app/intelligence/expansion.py`, `backend/app/api/expansion.py`, `pipelines/intelligence/expansion.py`, `configs/intelligence/corporate_expansion_events.json` | Event contract, lifecycle, dedup pipeline, event study with placebo inference and power analysis. **Research-only:** every route returns 403 `owner_approval_pending` unless `RE_RESEARCH_PREVIEW=1` (decision 0004 P1, D1–D5 open). The 87-event register cites a specific release for every event but has not been verified by an analyst |
| School districts | `backend/app/intelligence/school_districts.py`, `backend/app/api/school_districts.py`, `pipelines/intelligence/school_districts.py`, `configs/intelligence/school_district_sources.yaml` | ACS rankings and detail with as-of, NCES crosswalk/enrollment parsers and a build hook. The NCES sources are in `configs/catalog.yaml` as `approved: false` (P2 D1). The institutional flag is "not assessed" until B26001 is added (D2). The home-value premium study is disabled (outside the spec: steering risk) |

## Interfaces between the two codebases

- The intelligence routers use the core API helpers (`ApiError`, `Snap`, `AsOf`, `_release_filters`, `attributions`) and read the same snapshot views.
- Expansion panels come from `backend/app/intelligence/power.load_panel`, which now takes `available_by` for point-in-time use.
- The school district tables are written by the core build into the snapshot directory (`school_district_*.parquet`); the API also accepts `data/intelligence/` for tables built by the module's CLI.
- The frontend shares `Shell`, `Async`, `Notice`, `useSelection` (snapshot and `as_of` in the URL) and `services/api`.

## Market data and indices (branch `alex/backend-intelligence`, 2026-12-06)

| Part | Code | State |
|---|---|---|
| Supply, employment and rates | `pipelines/census/bps.py`, `pipelines/bls/qcew.py`, `pipelines/freddie/pmms.py` | Census BPS county permits 2014–2025, QCEW annual covered jobs 2014–2025, PMMS weekly rates since 1971. Metros derived from complete 2023 member counties ([sources](research/market-data-sources.md)) |
| Listing data | `pipelines/realtor/inventory.py` | Built and tested; not fetched until owner decision 18 |
| Market indices | `backend/app/analytics/indices.py`, `backend/app/api/indices.py` | Seven experimental indices and an opportunity ranking: equal-weighted percentile ranks of named components, strict as-of, cached per snapshot ([spec](specs/market-indices.md), [validation](research/index-validation.md)) |
| Freshness monitor | `backend/app/api/freshness.py`, `configs/freshness.yaml` | Newest period and download per source against proposed thresholds |
| Expansion checks | `scripts/verify_expansion_sources.py`, `scripts/expansion_outcomes.py` | Corroboration of cited pages; descriptive county jobs and permits beside announced jobs |
