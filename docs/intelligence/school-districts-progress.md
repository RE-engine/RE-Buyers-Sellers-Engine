# School District Intelligence Module — Progress, Evidence & Blockers

Updated: 2026-12-05 on branch `alex/agy-intelligence` (based on `4234fb5`).
Status: **Engineering, crosswalks, institutional flagging, and descriptive differential investigation complete within module scope; owner decisions D1–D3 open; school performance deferred.**

## 1. Sources Researched & Provenance

Cataloged in `configs/intelligence/school_district_sources.yaml`:

1. **NCES Common Core of Data (CCD) — LEA Directory (`ccd_lea_029`) & Membership (`ccd_lea_052`)**
   - Portal: `https://nces.ed.gov/ccd/ccddata.asp` | Unauthenticated REST mirror: `https://educationdata.urban.org/api/v1/school-districts/ccd/enrollment/`
   - License/Rights: U.S. Government public domain (17 U.S.C. 105); $0 cost, no API key required.
   - Reporting date: Annual October 1 fall membership by school year (`2018-2019` onward).
   - Privacy & Suppression: Decodes `-1`, `-2`, `-9` to `null` with `missing_reason`; ingests total and grade-band aggregates (`PK-5`, `6-8`, `9-12`) only and never exposes race/ethnicity/sex breakdowns for housing targeting.

2. **NCES EDGE Geographic Relationship Files (GRF)**
   - Portal: `https://nces.ed.gov/programs/edge/Geographic/RelationshipFiles`
   - License/Rights: U.S. Government public domain spatial relationship tables; $0 cost.
   - Coverage: Maps 7-digit `LEAID` to counties (`STATEFP+COUNTYFP`), CBSAs, tracts, and ZCTAs with `LANDAREA` and `WATERAREA`.

3. **U.S. Census Bureau School District Review Program (SDRP) & TIGER/Line**
   - Portal: `https://www.census.gov/programs-surveys/sdrp.html`
   - Reporting date: Annual January 1 boundary reference (`sd2019`..`sd2025`), covering unified (`970`), elementary (`950`), and secondary (`960`) school districts.

4. **Census ACS Group Quarters (`B26001`) & Armed Forces (`B23025`)**
   - `B23025` is already in `configs/catalog.yaml`; `B26001` (`B26001_001E`, `B26001_001M`) is documented as a 1-line addition in `docs/intelligence/integration-guide.md`.

## 2. Implemented Capabilities

- **Pipeline (`pipelines/intelligence/school_districts.py`):**
  - `parse_edge_grf_county`: Builds county and OMB 2023 metro crosswalks (`school_district_crosswalk.parquet`), rolling up multi-county districts into metros without double counting.
  - `build_boundary_comparability`: Compares consecutive district boundary vintages (`school_district_comparability.parquet`), classifying districts as `unchanged`, `minor_adjustment` (`<= 1%` area shift, comparable), `boundary_changed` (`> 1%`), `split`, `merged`, `created`, or `retired` (non-comparable).
  - `parse_ccd_membership_csv` & `parse_urban_enrollment_json`: Produces `school_district_enrollment.parquet` with grade bands and suppression handling.
- **Analytics (`backend/app/intelligence/school_districts.py`):**
  - `district_change`: Implements `Change | Unavailable(reason)` from `docs/specs/school-district-migration.md`, permitting cross-vintage comparisons only when boundaries are certified comparable and ACS 5-year windows are non-overlapping, with Census 90% MOE significance tests.
  - `districts_in_market`: County and metro district overlap queries.
  - `evaluate_institutional_flag`: Flags districts where either armed forces (16+) share or group quarters population share meets/exceeds the **10% proposed threshold** (`0004` P2 D2-a), propagating Census approximation MOEs.
  - `compare_enrollment_and_migration`: Side-by-side NCES enrollment growth and ACS household mobility with explicit separate-universe warnings.
  - `investigate_housing_premium`: Within-market (county/metro/state fixed effects) MOE-weighted WLS + OLS regression of `log(acs_median_home_value)` on observable non-protected housing and household controls (`log(income)`, `homeownership_rate`, `vacancy_rate`, `households_with_children_share`, district type, optional enrollment growth and boundary-instability indicator), with HC1 robust SEs, combined model + survey-MOE 90% uncertainty intervals, and explicit exclusion accounting for top/bottom-coded medians, CV > 30% estimates, missing data, and institutional districts.
- **API & UI:**
  - Router: `backend/app/api/school_districts.py` (`/api/v1/intelligence/school-districts/{status,in-market,rankings,{geo_type}/{geo_id}/detail,premium-analysis}`)
  - Frontend: `frontend/src/app/school-districts/page.tsx`, `frontend/src/components/intelligence/SchoolDistrictDashboard.tsx`, `frontend/src/components/intelligence/PremiumChart.tsx`

## 3. Benchmarks

Measured via `uv run python scripts/benchmark_intelligence.py` on national-scale synthetic tables (13,000 districts across 3,000+ counties / 380 metros):
- Parse EDGE GRF county & metro rollup (13k districts -> 26k links): **1,487.38 ms** (53.19 MB)
- Build boundary comparability table (13k districts): **610.28 ms** (19.75 MB)
- Parse CCD membership (13k districts): **519.39 ms** (28.82 MB)
- Export all three Parquet tables (52k total rows): **13,643.23 ms** (3.79 MB)
- Within-market WLS + OLS housing differential regression (1,000 districts across 50 metros): **234.38 ms** (1.18 MB), recovering `within_r2 = 0.9438`.

## 4. Remaining Blockers & Deferred Scope

| Item | Status | Notes |
|---|---|---|
| **D1 (NCES & relationship file approval)** | Open | Parsers and schemas are built; downloading live federal archives into `data/` awaits D1 approval and network ingest. |
| **D2 (Institutional/military display policy)** | Open | Implemented proposed D2(a) 10% threshold flag on rankings and detail views, plus optional `exclude_institutional` filter. |
| **D3 / B5 (School performance & outcomes)** | **Deferred** | Test scores, ratings, graduation rates, and college admission probabilities are strictly excluded due to fair-housing steering risk. |
| **B3 (School attendance zones)** | **Blocked** | No comprehensive national public source exists; house-to-school assignment remains unavailable. |
| **`B26001` in core ACS catalog** | Pending 1-line config | `configs/catalog.yaml` was left untouched to avoid core merge conflicts; see `docs/intelligence/integration-guide.md`. |

## Integration status (2026-12-05)

Merged into `alex/development` by `d121174`, with follow-ups `8527d0a`, `d6fe86f` and `5c56288`. The core-engine side made these changes at integration; see `docs/progress.md`, "Integration of the intelligence modules":
- Expansion routes are behind a server-side research gate (403 `owner_approval_pending` unless `RE_RESEARCH_PREVIEW=1`), because D5 is open.
- The register is labeled an unreviewed draft. 72 of 76 events cite only a news index, and `evidence_specific` marks them.
- `as_of` limits event-study outcomes as well as events. The `fhfa_county_annual` and `pep_metro_v2025` panels were fixed.
- `premium-analysis` is disabled as outside the school district spec. The institutional flag is `null` ("not assessed") without inputs. District detail honors `as_of` and one ACS product.
- An approval-gated NCES entry in `configs/catalog.yaml` and a build hook replace the manual CLI step for snapshots.

## 5. Independent Audit & Ingestion/Methodology Hardening (`alex/agy-final-audit`, 2026-12-06)

- **Authoritative Source Verification (`configs/intelligence/school_district_sources.yaml`):**
  - Audited live NCES EDGE documentation (`EDGE_SDGRF_TECHDOC.pdf`) and verified `GRF18.zip`–`GRF25.zip` (`45.6–59.4 MB` HTTP 200, covering `2013`–`2025` TIGER legal boundaries effective January 1 with updates through May). Confirmed EDGE archives bundle `.xlsx` and `.sas7bdat` tables (not `.csv`) across 11 geographic relationship files (`grfxx_lea_county`, `grfxx_lea_cbsa`, etc.).
  - Verified NCES CCD `ccd_lea_029` / `ccd_lea_052` portal (`pubagency.asp` HTTP 200), Census `TIGER2024`–`TIGER2026` (`UNSD`/`ELSD`/`SCSD`), and NCES EDGE SABS (`nces.ed.gov/programs/edge/sabs`): confirmed **B3 attendance-zone gap** — only discontinued experimental `SY 2013-14` (`SABS_1314.zip`) and `SY 2015-16` (`SABS_1516.zip`) files exist publicly; no synthetic catchment invention is permitted.
- **Ingestion & API Fixes (`pipelines/intelligence/school_districts.py`, `backend/app/api/school_districts.py`, `backend/app/intelligence/school_districts.py`):**
  - Added pure-stdlib `.xlsx` XML parser (`_read_xlsx_bytes`) + `member_hint` zip selection (`_lea_county`, `_lea_cbsa`, `029`, `052`) so official EDGE `GRF25.zip` bundles do not mistakenly read `_lea_aiannh` first or fail on `.xlsx` extension.
  - Added `parse_edge_grf_cbsa()`, `parse_ccd_directory_csv()` (`GSLO`/`GSHI` grade-span inference), `build_multi_vintage_comparability()`, and SHA-256 input manifests in `school_district_pipeline_report.json` while keeping `configs/catalog.yaml` `approved: false` (pending P2 D1).
  - Fixed `in_market` API bug (now loads institutional inputs across `unified`, `elementary`, and `secondary` districts) and `district_detail` `product=product` pass-through to `district_change()`.
  - Added within-market CR1 cluster-robust standard errors (`_cluster_se`), `dof_adjusted_rmse_log`, and ACS 2025 `$3,000,001` top-coding metadata to `investigate_housing_premium()`, while keeping `/premium-analysis` 403 `out_of_approved_scope` and D3 school outcomes excluded.
  - Exposed B3 SABS archival status and accessible tabpanel ARIA controls in `SchoolDistrictDashboard.tsx` and `/status`.
