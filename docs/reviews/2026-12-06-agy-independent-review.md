# Independent Engineering & Econometric Review (AGY Final Audit)

**Date:** 2026-12-06  
**Reviewer:** Antigravity (worktree `alex/agy-final-audit`)  
**Target Branch Reviewed:** Consolidated baseline (`0efff30`) alongside live read-only snapshot `snap-18ef46a8de0ed31f`  
**Scope:** Independent verification of core-engine pipelines, API/analytics/forecasting, corporate expansion econometrics (`+0.80%`, `p=0.071`), and school district intelligence, without modifying Claude's core files (`alex/development`).

---

## Executive Summary

The consolidated RE Buyers & Sellers Demographic Intelligence Engine is structurally strong: immutable promoted snapshots (`build.json`, SHA-256 raw manifests), strict `available_from` point-in-time boundaries across the forecasting/backtesting pipeline, explicit server-side owner gates (`RE_RESEARCH_PREVIEW=1` 403 gate for expansion routes; 403 `out_of_approved_scope` for `/school-districts/premium-analysis`; `approved: false` for `school_districts` in `configs/catalog.yaml`), parameterized DuckDB queries on user inputs, and clean separation of ACS 1-year vs 5-year estimates and Census vs IRS vs NCES universes.

However, independent code inspection and live read-only auditing against `snap-18ef46a8de0ed31f` uncovered **two high-impact methodological defects** in the core/panel data flow, **four subtle core-engine defects / edge cases**, and **concrete econometric explanations** for both the baseline `+0.80%` (`p=0.071`) corporate expansion finding and school-district regression limitations. All intelligence-module findings have been fixed directly on `alex/agy-final-audit`; core-engine findings below are documented separately so Claude can resolve them without merge conflicts.

---

## 1. Core-Engine Issues Reported for Claude (No Core Files Edited on This Branch)

| Severity | Component | Location | Defect & Impact | Recommended Fix |
|---|---|---|---|---|
| **High** | FHFA HPI CBSA Mapping | `pipelines/fhfa/hpi.py:61-65` | `if cbsa_titles.get(pid) != name:` skips every parent MSA whose FHFA all-transactions index is published as **Metropolitan Divisions** or uses a slightly different OMB title string. Verified missing from `fhfa_hpi_at_nsa` in `snap-18ef46a8de0ed31f`: **Dallas (`19100`), Atlanta (`12060`), Los Angeles (`31080`), Detroit (`19820`), Washington DC (`47900`)**, among other multi-division CBSAs. This omits major U.S. housing markets from core rankings/momentum and forces **9 audited corporate events** out of the metro event study (`geo_not_in_panel`). | Retain valid parent CBSAs where codes match after normalizing `"Metro Area"` / OMB suffixes, and explicitly document or population-weight Metropolitan Division rollups when only MD series exist. Expose division-exclusion counts in `build.json`. |
| **Medium** | Point-in-time `as_of` Leakage in Signals | `backend/app/analytics/signals.py:141-159` | `price_momentum()` filters the subject series using `first_available_from <= as_of` rather than `available_from <= as_of`, while `pipelines/fhfa/hpi.py:4,80` notes `fhfa_hpi_at_nsa` carries `revised_vintage_values`. Thus `as_of` queries can return **post-`as_of` revised HPI values** for pre-`as_of` quarters. Additionally, the `peer` `percent_rank()` subquery on lines 150-155 omits both `as_of` and release deduplication filters. | Add an explicit `"point_in_time_semantics": "first_publication_vintage_revised_values"` disclosure (or align to `available_from` where vintage snapshots exist) and apply matching `first_available_from` / single-release filtering inside the `peer` CTE. |
| **Medium** | Release Ordering & Metric Validation | `backend/app/api/v1.py:216-226, 438-445` | (1) `_latest_release()` sorts `ORDER BY o.period_end DESC, o.available_from DESC NULLS LAST, o.release_id DESC LIMIT 1`. String sorting `release_id DESC` can pick `acs5_...` over `acs1_...` or vice versa unpredictably on ties (unlike `scenarios.py`, which explicitly ranks product priority). (2) `_validate_metric()` falls back to `SELECT 1 FROM observations WHERE metric_code = ?` if a metric is missing from `store.metric_catalog`, allowing undocumented observation codes to skip `status` gate checks. | Normalize product tie-breaking explicitly (`acs1` vs `acs5` per endpoint contract) and reject or warn on metrics absent from `configs/metrics.yaml`. |
| **Low** | Segmentation Low-Reliability Medians | `backend/app/analytics/segments.py:232-237` | Cluster `medians` are computed across all complete members `V[m, j]` — including low-reliability geographies where `fit` is `False` (`CV > 30%`) — even though centroids `C` were cleanly fitted only on `fit`. | Compute/report `fitted_medians` (`m & fit`) separately alongside full-cluster medians so high-MOE tracts/counties cannot skew reported segment typicals. |
| **Low** | SQL Path Interpolation Hygiene | `backend/app/services/store.py:89`, `backend/app/analytics/segments.py:296` | `CREATE VIEW ... read_parquet('{path}')` uses raw f-strings without escaping `'`. While `path` comes from validated `snap-` directories (not user strings), defensive quote escaping is safer. | Escape `'` via `.replace("'", "''")` consistently across Parquet view creation helpers (matching `pipelines/intelligence/school_districts.py`). |

### Verified Strengths in Core Engine (No Defects Found)
- **Snapshot Immutability & Read-Only Store:** `Store` (`backend/app/services/store.py`) opens read-only views over `processed/snap-<hex16>/v1/*.parquet` bounded by strict regex `^snap-[0-9a-f]{16}$`. Zero write paths exist from GET endpoints.
- **CSV Formula Injection Defense:** Sanitization (`=`, `+`, `-`, `@` prefix escaping) verified in `api_fixture.py` / `v1.py` export paths.
- **Forecasting Backtests:** `backend/app/forecasting/backtest.py` and `run.py` strictly slice training horizons by `available_from <= origin` (`origin = cutoff`), preventing lookahead leakage in walk-forward horizon evaluations.

---

## 2. Independent Econometric Audit of Corporate Expansion Event Study (`+0.80%`, `p=0.071`)

We audited the consolidated baseline's real-snapshot finding on `snap-18ef46a8de0ed31f` (`fhfa_hpi_at_nsa`, 373 CBSAs, `2000Q1`–`2026Q3`): `+0.80%` (`n=41`, randomization `p=0.071`, `multi_pre_covariate`). **We preserved all specifications without p-hacking.** Inspection revealed **four specific econometric issues**:

1. **Severe Pre-Trend Imbalance (`pre_trend_p_value = 0.009` in baseline):**
   - Inspecting `_pre_feature_vector()` (`backend/app/intelligence/expansion.py:199`) showed that `multi_pre_covariate` matched on 4 noisy individual NSA quarter-over-quarter diffs (`y[t] - y[t-1]`) plus cumulative level `y[base]`, without including the net `pre`-period trajectory `y[base] - y[base - pre]`. Because Mega-Project announcements disproportionately target already-booming metros, treated markets drifted monotonically upward *before* `t0` (`k=-4: -0.561%` -> `k=-1: 0.00%` relative to controls, `mean_pre_gap = +0.605%`, `p=0.009`).
   - Switching `matching="pre_trend"` on the exact same baseline panel eliminated the pre-trend imbalance (`pre_trend_p_value = 0.56`, `mean_pre_gap = +0.017%`), yielding `+1.091%` (`p=0.052`), **but still failed out-of-sample forecast usefulness**.
   - **Fix Applied (`M1`):** Added the strictly pre-treatment cumulative delta `y[base] - y[base - pre]` into `_pre_feature_vector()` so `multi_pre_covariate` jointly balances short-run seasonality, cumulative pre-trend, and baseline HPI level. On the expanded audited register (`n=48` international / `n=53` all-scope), pre-trend imbalance narrows (`pre_trend_p_value = 0.021` on `multi_pre_covariate`, `0.656` on `pre_trend`), though positive selection into boom markets remains visible and is flagged by automated `pre_p < 0.05` warnings.
2. **Control-Pool Contamination Bug (Fixed in `M1`):**
   - Previously, `events_to_panel_inputs()` filtered out domestic, cancelled, and overlapping events *before* `advanced_event_study()` built `treated_at`. Consequently, major domestic/excluded events (e.g., Intel New Albany `18140`, Micron Clay `45060`, TI Sherman `43300`, Eli Lilly Lebanon `26900`, Ford Marshall `12980`) leaked directly into matched control pools for other treated events.
   - **Fix Applied (`M1`):** Passed `contaminated_events` covering ALL register events (`scope="all"`, `exclude_cancelled=False`, `include_closures=True`) into `advanced_event_study()`. Across the real snapshot, this blocked **1,394 to 2,562** contaminated control-event pairs.
3. **Calendar-Time Cross-Sectional Clustering & Leave-Future-Out Utility:**
   - Mega-project announcements cluster heavily in `2021Q4–2023Q1` (CHIPS Act & IRA wave), violating cross-sectional independence assumed by single-draw randomization.
   - **Fix Applied (`M1`):** Added `calendar_clustered_se` and `calendar_clustered_p_value` (grouping by period `t0`) without altering the primary estimator.
   - **Real-Snapshot Results (Audited 87-Event Register on `snap-18ef46a8de0ed31f`):**
     - `fhfa_metro_quarterly` (`international`, `multi_pre_covariate`, `n=48`): `+0.869%` (`p=0.024`, `cal_p=0.035`, `pre_p=0.021`), **leave-future-out MAE change = `-19.82%` (`no_out_of_sample_gain`)**.
     - `fhfa_metro_quarterly` (`international`, `pre_trend`, `n=48`): `+1.121%` (`p=0.041`, `cal_p=0.023`, `pre_p=0.656`), **MAE change = `-12.35%` (`no_out_of_sample_gain`)**.
     - `fhfa_county_annual` (`international`, `multi_pre_covariate`, `n=45`): `+1.085%` (`p=0.112`, `cal_p=0.0273`, `pre_p=0.678`), MAE change = `-1.54%`.
     - **Conclusion:** Even after replacing 72 generic index URLs, auditing all 76 records, adding 11 verified events, and blocking control contamination, historical abnormal shifts remain **descriptive associations that degrade out-of-sample HPI forecasting accuracy**. Keeping the research-only `403` gate (`RE_RESEARCH_PREVIEW=1`) and open owner decisions **D1–D5** intact is strongly supported.
4. **Confounding & Missing Metro Divisions:**
   - `geo_not_in_panel` (now separated from `incomplete_window` in `M1`) explains 9 excluded metro events (`Dallas 19100`, `Atlanta 12060`, `Detroit 19820`, `DC 47900`, `LA 31080`) caused by `pipelines/fhfa/hpi.py:63`. Simultaneously, `2020–2024` remote-work migration, state tax incentives, and Fed tightening confound metro-level HPI shifts.

---

## 3. School District Intelligence Methodology & Pipeline Audit

1. **Authoritative NCES EDGE Archive Format Defect (Fixed in `M2`):**
   - Inspection of live NCES `EDGE_SDGRF_TECHDOC.pdf` (8 pages) and HTTP Range checks of `GRF18.zip`–`GRF25.zip` (45.6–59.4 MB each, all HTTP 200) proved that official EDGE GRF ZIP archives bundle 11 tables in **`.xlsx` and `.sas7bdat` format — never `.csv`**, with `grfXX_lea_aiannh` appearing first alphabetically before `grfXX_lea_county` and `grfXX_lea_cbsa`.
   - Prior `pipelines/intelligence/school_districts.py:_open_csv_rows()` opened the *first `.csv`* inside a ZIP and crashed on `GRF25.zip`. **Fixed in `M2`** with a zero-dependency stdlib `.xlsx` parser + `member_hint` selection, plus direct `parse_edge_grf_cbsa`, `parse_ccd_directory_csv` (`ccd_lea_029` grade-span inference `GSLO`/`GSHI`), and `build_multi_vintage_comparability`.
2. **API Bugs Found & Fixed in `backend/app/api/school_districts.py` (`M2`):**
   - `in_market` (`line 201`) previously queried `_institutional_inputs_by_geo(snap, "school_district_unified")` only, causing elementary and secondary districts overlapping a market to show `flagged: None` even when data existed. Fixed to merge across all three `school_district_*` geo types.
   - `district_detail` (`line 315`) omitted `product=product` when calling `district_change()`, breaking cross-vintage checks when `product="acs1"`. Fixed.
3. **Housing Differential Methodology (`investigate_housing_premium`) Audit:**
   - The within-market FE estimator previously reported HC1 standard errors ignoring within-CBSA/within-state error correlation across districts, and used `N` unadjusted for fixed-effect degrees of freedom in `rmse_log`.
   - **Fixed in `M2`:** Added CR1 market-clustered standard errors (`_cluster_se`), `cluster_t_stat`, and `dof_adjusted_rmse_log`, plus explicit ACS top-code documentation (`$2,000,001` for 2023 ACS, `$3,000,001` for 2025 ACS, `$250,001` income). Endpoint `/premium-analysis` remains **403 `out_of_approved_scope`**, and school performance outcomes (**D3**) remain strictly excluded.
4. **Attendance-Zone Boundary Gap (`B3`):**
   - Verified on `nces.ed.gov/programs/edge/sabs`: national public SABS releases exist **only** for `SY 2013-14` (`SABS_1314.zip`) and `SY 2015-16` (`SABS_1516.zip`), now discontinued/experimental. Surfaced cleanly in `/api/v1/intelligence/school-districts/status` (`attendance_zone_gap`) and `SchoolDistrictDashboard.tsx` without fabricating boundaries.

---

## 4. Security, Privacy, and Governance Verification

- **No bypasses of approval gates:** `RE_RESEARCH_PREVIEW=1` remains required (else HTTP `403 owner_approval_pending`) on `/api/v1/intelligence/expansion/*`; `school_districts` in `configs/catalog.yaml` remains `approved: false`; `/api/v1/intelligence/school-districts/premium-analysis` returns HTTP `403 out_of_approved_scope`.
- **No protected demographics used in modeling or ranking:** CCD parser extracts only total & grade-band fall enrollment (`total`, `PK–5`, `6–8`, `9–12`); housing differential excludes race/ethnicity/national-origin covariates explicitly (`protected_characteristics_excluded: True`).
- **Zero-dollar constraint & non-interference:** All candidate federal datasets verified public-domain (`17 U.S.C. 105`), unauthenticated HTTP 200. Shared data `/Users/alexpark/Projects/RE-Buyers-Sellers-Engine/data` accessed read-only; Claude's worktree left completely untouched.
