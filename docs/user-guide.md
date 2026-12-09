# RE Buyers & Sellers Intelligence Engine — Analyst User Guide & Stakeholder Demo

## 1. Local Launch & Verification

```sh
# First time only (about 2.4 GB of downloads, then about 3 minutes of build): see docs/installation.md
uv sync --frozen && npm --prefix frontend ci
uv run python scripts/ingest.py && uv run python -m pipelines.build
uv run python -m backend.app.forecasting.run && uv run python -m backend.app.analytics.segments

# Launch UI + API locally (serves frontend/out on 127.0.0.1:8000, loopback only)
bash scripts/dev.sh

# In another terminal: confirm snapshot readiness (expected: "data_status": "ready")
curl -s http://127.0.0.1:8000/api/v1/health
```

> **Static UI rebuild (macOS sandbox note):** Run `cd frontend && npx next build --webpack` when rebuilding static assets under `frontend/out/`.

---

## 2. Platform Architecture & Modules

| Module | Route | Purpose |
|---|---|---|
| **Command Center** | `/` | Market summary across buyer demand, seller pressure, affordability, supply, macro rates (PMMS), emerging signals, and source freshness. |
| **Market Profile** | `/explore/` | Deep-dive single-geography dossier (overview, buyers, homeowners, housing supply, migration, peers, signals, trends). |
| **Market Screener** | `/screener/` | Multi-indicator quantitative screener across metros, counties, or states with population floors, CV reliability gates, IQR outlier/scatter lab, URL configs, and CSV export. |
| **Geographic Map** | `/map/` | Offline MapLibre vector/GeoJSON choropleth by quintiles with state drill-down, county focus, frequency selectors (`monthly`/`quarterly`), watchlist pinning, and table view. |
| **Compare Markets** | `/compare/` | Single-release side-by-side comparison (2–5 markets) with 90% MOE statistical significance tests, territorial-overlap guards, and multi-metric matrix. |
| **Historical Replay** | `/history/` | Dual-date `as_of` point-in-time comparison (`Date A` vs `Date B`), revision/availability flags, un-spliced trajectories, and source release timelines. |
| **Rankings** | `/rankings/` | Cross-sectional single-release rankings with CV > 30% exclusion counters and frequency selection (`bps_units_*` monthly, `qcew_employment` quarterly). |
| **Market Indices** | `/indices/` | Experimental equal-weighted percentile composites (requires merged `alex/backend-intelligence` routes); labeled strictly descriptive and non-predictive. |
| **Research Workspace** | `/workspace/` | Local browser persistence (`localStorage`) for watchlists, recent markets, saved screens/comparisons, notes, bookmarks, preferences, and schema-validated JSON import/export. |
| **Report Builder** | `/reports/` | Multi-market institutional brief builder with selectable sections, print/PDF styling, standalone HTML export, and formula-safe CSV downloads. |
| **Forecasts** | `/forecasts/` | Walk-forward `<12m` property-value growth projections, MAE/MASE/Diebold–Mariano p-values, 80% empirical/adaptive intervals, and prospective ledger tracking. |
| **Mortgage Scenarios** | `/scenarios/` | Deterministic payment and 30%-burden arithmetic (`price_at_threshold`, `±2pp / ±10%` sensitivity matrix) listing all excluded carrying costs. |
| **Corporate Expansion** | `/expansion/` | Draft announcement lifecycle & matched-control event study (HTTP `403 owner_approval_pending` unless `RE_RESEARCH_PREVIEW=1`). |
| **School Districts** | `/school-districts/` | Descriptive ACS resident profiles and >=10% institutional flags (`D1–D3` deferred for school outcomes and crosswalks; attendance zones blocked `B3`). |
| **Data Quality Command Center** | `/data/` | Snapshot health, freshness SLA statuses, restricted dataset disclosures, missing-data taxonomy, release hashes, coverage, and metric definitions. |

**Productivity Shortcuts:** Press `/` or `Ctrl/Cmd + K` anywhere outside text inputs to open the Global Market Search & Navigation Palette. Use **Copy Cite** in the top context bar to copy the active snapshot ID, `as_of` cutoff, and market key.

---

## 3. Reproducible Stakeholder Demo Sequence (15 Minutes)

1. **Macro Discovery (`/`)**: Confirm `"Snapshot"` indicator is green (`ready`) and highlight FRED PMMS rates, national permits (`BPS`), and QCEW payroll baselines.
2. **Multi-Indicator Screening (`/screener/`)**: Select `Metro area`, load template `"Net IRS Filer Inflow >= 0.5% · Permits >= 500"`, toggle `"Show distribution & scatter charts"` to inspect IQR outliers and Pearson/Spearman correlation (`association only`), select 2–3 metros, and click `"Compare Markets"`.
3. **Overlap & Significance Guards (`/compare/?geos=metro:12420,county:48453`)**: Compare Austin MSA vs Travis County (`acs_price_to_income` or `acs_homeownership_rate`) — note territorial overlap suppresses misleading pairwise z-tests (`Not tested (areas overlap)`).
4. **Small-Sample Uncertainty (`/explore/?geo=county:48301`)**: Inspect Loving County, TX (`ACS 1-year` suppressed below `65k` pop; `Median home value` shows `Unavailable: not_computable`; derived `Homeownership rate` `11.1% ±8.8%` triggers automatic `○ Unreliable (CV > 30%)` client/server grading).
5. **Migration Divergence (`/history/?geo=county:48453`)**: Compare `Date A = 2024-07-01` vs `Latest snapshot`. Contrast Census PEP positive net migration against IRS tax-filer out-migration (`-9,351` in 2022) and verify why FHFA HPI is hidden under strict historical `as_of` replay (`available_from: null`).
6. **Sub-12m Forecasting (`/forecasts/?geo=metro:12420`)**: Review `<12m` horizon constraint, MAE/MASE vs naive, clustered 80% interval SE, and `passes_retrospective_backtest_pending_approval` caveat (revised FHFA history; no covariates beat momentum).
7. **Configurable Brief (`/reports/?geos=metro:12420,county:48453`)**: Toggle sections, attach a local workspace note, and demonstrate **Print / Save PDF** alongside **Export CSV** provenance headers.
8. **Governance Gates (`/expansion/`, `/school-districts/`, `/data/`)**: With `RE_RESEARCH_PREVIEW=0`, verify `403 owner_approval_pending` on `/expansion/` and `403 out_of_approved_scope` on school premium modeling.

---

## 4. Explicit Limitations & Non-Goals

- **No ZIP/ZCTA or Parcel Granularity:** Supported levels are nation, state, OMB 2023 metro (CBSA), county, and Census school districts.
- **Rent and Property Tax are Census Medians:** `acs_median_gross_rent` is what current renters pay (not asking rents); `acs_median_real_estate_taxes` is owner-reported. Capped values display as `$3,500+` / `$10,000+` (flag `top_coded`) and are left out of distribution statistics.
- **No Active Listings / Days on Market:** Realtor.com (`rdc_*`) remains blocked pending owner decision item 18.
- **Retrospective Forecast Backtests Only:** Historical FHFA files carry `revised_vintage_values`; prospective real-time accuracy awaits horizon maturation in the ledger.
- **Aggregate Fair-Housing Compliance:** No individual consumer targeting, credit underwriting, appraisal valuation, or school-steering scores are generated.
