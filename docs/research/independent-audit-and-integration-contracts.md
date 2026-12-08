# Independent Public-Data Audit, Acquisition Readiness & Integration Contracts

**Branch:** `alex/nationwide-frontend` · **Date:** 2026-12-07 · **Verified UI Baseline:** Commit `7ef1166` (89/89 Playwright E2E + Axe WCAG 2.1 AA, 55/55 Vitest unit tests, `next build` 26/26 static routes on `snap-5d94e2836bf3e0e7` v8)

This document synthesizes the independent public-data discovery sweep across all 50 states + D.C., licensing & zero-credential audits, empirical data-quality checks on build v8 (`73.19M` rows across `/api/v1/coverage/registry` and `/api/v1/small-areas/*`), remaining nationwide workflow defects, and exact frontend data contracts for transform version 9 (`region`, Census NRS/SOC/HVS metrics, `/api/v1/parcels/status`, and `/api/v1/transactions/summary`).

---

## 1. Recorded Property Sales & Parcel Registry Summary (50 States + D.C.)

All 51 jurisdictions in [nationwide_acquisition_registry.json](file:///Users/alexpark/Projects/RE-Nationwide-Frontend/docs/research/nationwide_acquisition_registry.json) have been audited against empirical HTTP/API probes:

- **Tier 1 — Verified Recorded Sale Prices & Characteristics (Zero Credentials, Column-Selective Streaming):**
  1. **Already integrated in `alex/nationwide-backend` (v9 `configs/property_sources.yaml`, Decision N3):** District of Columbia (`DC_OTR_SALES` + CAMA CC BY 4.0), Florida (`FL DOR` 67 counties SDF Ch. 119 public records), Maryland (`MD SDAT` via MD iMAP), New Jersey (`NJ MOD-IV composite` NJOGIS), New York City (`DOF Annualized + Rolling Sales` & `DCP PLUTO`).
  2. **Next Highest-Value Recorded-Sale Candidates Ready for Terms Review & Staged Ingestion:**
     - **Cook County, IL (`wvhk-k5uv`):** Socrata JSON/CSV API verified HTTP 200 with **`2,716,366` recorded sales (`1971-09-15` to `2026-10-30`)**. Built-in quality flags (`is_multisale`, `num_parcels_sale`, `sale_filter_less_than_10k`, `sale_filter_deed_type`, `sale_filter_same_sale_within_365`). **PII Guardrail:** `$select` must omit `seller_name` and `buyer_name` before network transfer.
     - **Allegheny County / Pittsburgh, PA (WPRDC `5bbe6c55-bce6-4edb-9d04-68edeb6bf7b1`):** CKAN Datastore API verified HTTP 200 under **`Creative Commons CCZero (CC0)`** with **`509,114` recorded property sales** (`SALEDATE`, `PRICE`, `DEEDBOOK`, `DEEDPAGE`, `SALECODE`, `SALEDESC` for arm's-length vs. non-market classification). Zero PII columns in sale table; zero commercial licensing barriers.
     - **Philadelphia, PA (`phl.carto.com`, `opa_properties_public`):** CARTO SQL API verified HTTP 200 with **`583,739` rows through `2026-10-26`** (`sale_date`, `sale_price`, `market_value`, `total_livable_area`, `year_built`, `census_tract`). **Cleaning Guardrail:** omit `owner_1`/`owner_2`/mailing fields in SQL `SELECT` and filter malformed historical `sale_date` outliers (`206-...`).
     - **Massachusetts Statewide (`services1.arcgis.com/hGdibHYSPO59RG1h/.../Massachusetts_Property_Tax_Parcels/FeatureServer/0`):** ArcGIS REST FeatureServer verified HTTP 200 (`maxRecordCount=2000`) with **`2,560,119` parcels across 351 towns** — bypassing the `403 WAF` on `mass.gov`! Carries `LS_DATE`, `LS_PRICE`, `TOTAL_VAL`, `BLDG_VAL`, `LAND_VAL`, `YEAR_BUILT`, `BLD_AREA`, `RES_AREA`, `USE_CODE`. **PII Guardrail:** strip `OWNER1`, `OWN_ADDR`, `OWN_CITY`, `OWN_STATE`, `OWN_ZIP`, `OWN_CO` via `outFields`.
     - **King County / Seattle, WA (`gismaps.kingcounty.gov/.../KingCo_PropertyInfo/MapServer/3` & `/2`):** Verified HTTP 200 zero-key with **`110,789` recent 3-year property sales** (`ExciseTaxNum`, `SaleDate`, `SalePrice`, `RecNumber`) plus parcels (`LOTSQFT`, `APPRLNDVAL`, `APPR_IMPR`). **PII Guardrail:** exclude `Sellername`, `selleradd1` via `outFields`. Terms verified HTTP 200 at `kingcounty.gov/en/shared-topics/about-king-county/website/terms-of-use`.
     - **Minnesota Twin Cities (`Open_Data_Parcels` FeatureServer + MnGeo Commons):** Verified HTTP 200 (`SALE_DATE`, `SALE_VALUE`, `EMV_TOTAL`, `FIN_SQ_FT`, `YEAR_BUILT`). Exclude 11 `OWNER_*`/`TAX_*` PII columns via `outFields`.
- **Assessment / Geometry-Only Statewide Layers (Never Substitute Assessed Value for Sale Price):** San Francisco Assessor Roll (`wv5m-vpq2`, `3,934,467` rows, assessments + characteristics, no recorded sale price), Indiana IGIO (`Parcel_Boundaries_of_Indiana_Current`), Virginia VGIN (`VA_Parcels`), Vermont VCGI (`VTPARCELS`), Utah UGRC (`Parcels_Utah_LIR`, non-disclosure), NC OneMap, TX TxGIO (`CC0`), WV, DE, HI, AR, CT (`CTECO`).
- **Non-Disclosure States (12 States):** AK, ID, KS, LA, MS, MO, MT, NM, ND, TX, UT, WY do not mandate public deed sale-price disclosure. Only assessments (TX, UT, MT) or parcels exist; sales prices are genuinely unavailable without commercial MLS/closing-statement feeds.

---

## 2. Public Housing Listings, Days-on-Market & Historical Vintages Findings

- **Authorized Public Housing Listings / DOM / Price Cuts (Task 5):** **None exist nationwide or at state/municipal scale.** State GIS and county assessor/recorder portals publish assessments, characteristics, and post-closing deed transfers—never active/pending MLS asking prices, days on market, or listing price cuts. Public-domain Census **HVS** (`vacant-for-rent` asking rent, `vacant-for-sale` asking sale price), Census **NRS** (`months' supply` / new homes for sale), and Census **SOMA** (`multifamily absorption`) are the sole zero-key non-MLS benchmarks; **Realtor.com** (Decision 18), **Redfin** (non-commercial only, Decision N1), and **Zillow Research** (`zillow.com/corp/Terms.htm` HTTP 403, Category C pending human review) remain gated.
- **Recoverable Unrevised FHFA Vintages Without `FRED_API_KEY` (Task 6):** Direct `fhfa.gov/data/hpi/datasets` exposes only the latest revised release. However, **Internet Archive Wayback Machine CDX** (`web.archive.org/cdx/search/cdx?url=...&collapse=digest&filter=statuscode:200&output=json`) was empirically verified to hold **16+ distinct historical FHFA `hpi_master.csv` snapshots** spanning **2014–2016** (`DataTools/Downloads/.../HPI_master.csv`, ~760 KB–807 KB compressed) and **2024–2025** (`hpi/download/monthly/hpi_master.csv`, ~977 KB–1.12 MB compressed), allowing point-in-time historical reconstruction without ALFRED credentials.
- **FHFA National Mortgage Database (NMDB) & Federal Non-MLS Sources (Task 7):**
  - **FHFA NMDB Aggregate Statistics (`fhfa.gov/document/d/nmdb/`):** 15 public-domain zero-key ZIP/CSV bundles verified live, including:
    - `nmdb-outstanding-mortgage-statistics-all-quarterly.zip` (`3.73 MB`, quarterly from `2013Q1`)
    - `nmdb-new-mortgage-statistics-all-annual.zip` (`21.12 MB`)
    - `nmdb-mortgage-performance-statistics-all-quarterly.zip` (`1.35 MB`, quarterly 30/60/90+ day delinquency from `2002Q1` across Nation, 50 States + D.C., and Metros—an authoritative, WAF-free alternative to CFPB Mortgage Performance downloads which returned `HTTP 403`).
  - Verified CSV column schema: `["SOURCE", "FREQUENCY", "GEOLEVEL", "GEOID", "GEONAME", "MARKET", "PERIOD", "YEAR", "QUARTER", "MONTH", "SUPPRESSED", "SERIESID", "VALUE1", "VALUE2"]`. Note that `SUPPRESSED` must map to `missing_reason = "suppressed_by_source"` rather than `0`.
  - **Census EITS API vs. Bulk Files:** Empirically confirmed `api.census.gov/data/timeseries/eits/hv` returns `"Missing Key"` without credentials, whereas Census HVS (`histtab*.xlsx`), NRS (`sold_cust.xls`), and CHARS (`microdata.html`) bulk files require zero credentials (`2183763` integrates NRS/SOC/HVS into v9!).

---

## 3. Empirical Audit of Build v8 (`snap-5d94e2836bf3e0e7`) & Remaining Workflow Defects

Read-only DuckDB queries across v8 `coverage_registry.parquet`, `small_area_geographies.parquet`, and `small_area_releases.parquet` identified four high-impact empirical findings not caught by the prior 89 browser tests:

1. **Statistical Unreliability Rates Across Small Areas (`CV > 30%`):**
   - `block_group (census2020)`: **`45.1%`** of `latest_values` (`9,803,075 / 21,756,527`) carry `cv:unreliable`!
   - `tract (census2020)`: **`43.2%`** (`4,138,729 / 9,580,241`)
   - `place (acs2024)`: **`41.6%`** (`1,427,258 / 3,428,809`)
   - `county_subdivision (acs2024)`: **`39.6%`** (`1,509,478 / 3,815,221`)
   - `zcta (census2020)`: **`37.5%`** (`1,331,754 / 3,546,791`)
   - **Action:** Default `include_unreliable = false` and separated availability vs. reliability columns are mandatory across all small-area explorers.
2. **Connecticut Dual County Codes Inside `census2020` Tracts (`09001–09015` vs `09110–09190`):**
   - Because Connecticut switched from 8 legacy counties to 9 planning regions in 2022–2024 ACS releases while retaining `census2020` tract GEOID prefixes in earlier releases, `small_area_geographies` holds **both** `09001–09015` and `09110–09190` tracts under `geo_vintage = 'census2020'`. Filtering `/tracts/` by the latest `/rankings?geo_type=county&state=09` list returns only `09110–09190`. Analysts inspecting `2020–2021` legacy CT tracts must leave county blank or select all counties in CT.
3. **`fhfa_hpi_tract` & `fhfa_hpi_zip3` Have `available_from = NULL`:**
   - In `small_area_releases.parquet`, both `fhfa_hpi_tract` and `fhfa_hpi_zip3` carry `available_from = NULL` (`1` release each), and `/api/v1/small-areas/*` routes do not filter by `as_of`. If an analyst sets a top-bar `Data available as of` date in `Shell.tsx` and visits `/zcta/` (`zip3`) or `/tracts/`, small-area views must surface an explicit banner disclosing that `/api/v1/small-areas/*` ignores `as_of` cutoffs.
4. **Pending v9 Alignment Gaps (Tracked for Integration Once v9 Snapshot Finishes Building):**
   - `GeoType` / `parseGeo` / `GEO_TYPE_LABEL` must add `"region"` (Census Regions `1`–`4`) so Census NRS/SOC regional indicators render cleanly.
   - `transactions/page.tsx` and `parcels/page.tsx` must remove calls to `403 records_not_served` (`/transactions`, `/parcels/search` unless displaying intentional aggregate-only explanation), lock `property_type` disabled and `arms_length=true` in `/transactions/summary` (only accepts `state | county | tract`), and render `/parcels/status` `jurisdictions[]`, exclusion funnel counts (`duplicates`, `excluded_missing_price`, `excluded_nominal_price`, `excluded_non_market`, `excluded_multi_parcel`), and `property_*` KPIs cleanly.
   - Top-bar `Shell.tsx` `parseGeo` ignores active `zcta:` / `tract:` / `permit_office:` selections in `?geo=`, displaying `"Market: none selected"` when returning from `/zcta/` or `/tracts/`.

---

## 4. Exact Frontend Contracts for Transform Version 9

When `snap-4a1c6cb43a025437` (or newer v9 snapshot) completes its build, frontend integration requires:

1. **`GET /api/v1/parcels/status` Response Contract:**
   - `data.records_served: boolean` (`false` in aggregate-only mode)
   - `data.jurisdictions[]`: `{ group, fips, name, parcel_count, effective_date, parcels?, input_sales?, usable?, usable_residential?, duplicates?, excluded_missing_date?, excluded_missing_price?, excluded_nominal_price?, excluded_non_market?, excluded_multi_parcel? }`
   - `data.sources[]`: `{ source_id, kind, jurisdiction, category, terms_url, terms_quote, terms_note?, attribution, open_issue?, decision, serve_records }`
   - `data.counties[]`: `{ county_fips, name, sales_read, sales_usable, residential_sales_usable, first_sale, last_sale, history, parcels, residential_parcels }`
2. **`GET /api/v1/transactions/summary` Request & Validation Guardrails:**
   - Allowed `geo_type`: `"state" | "county" | "tract"` ONLY (guard against sending `"nation"`, `"metro"`, or `"region"`, which answer `422`).
   - Do **not** pass `property_type` or `arms_length=false` (server raises `422 unsupported_filter`).
   - Render `small_sample_warning` and null medians/quartiles/price-per-sqft whenever `missing_reason === "below_display_threshold"` (`< 30` qualifying sales).
   - Surface quality flags `last_sale_per_parcel` (MD/NJ latest complete year only), `roll_year_sales_file` (FL month-precision roll year), `parcel_count_current_roll` (turnover denominator uses current roll; omitted in NYC condos), `records_not_redistributed`, and `new_construction_only` (Census NRS/SOC).


## V9 Source-to-Warehouse Independent Verification Ledger (`snap-834d22e9340c2b55`, Dec 7, 2026)

Independent read-only DuckDB & Python checks reconciled raw files under `data/raw/` against `data/processed/snap-834d22e9340c2b55/v9/{property_sales,property_parcels,observations,small_area,small_area_geographies,small_area_relationships,small_area_releases}.parquet`:

1. **Raw File -> `property_sales.parquet` / `property_parcels.parquet` -> `observations.parquet` Reconciliation:**
   - **D.C. (`11001`, 2025):** Raw `dc_otr_sales` CSV contains 424,278 total rows (5,351 with `QUALIFIED='Q'` in 2025). In V9 `property_sales.parquet` for 2025, `2,890` usable residential (`arms_length`) + `2,127` usable non-residential (`arms_length`) + `172` excluded multi-parcel residential + `162` excluded multi-parcel non-residential = **5,351 exact**. Published 2025 residential `property_recorded_sales` = `2,890`, median sale price = `$1,000,000`, median price/sqft = `$626.88`, turnover = `2.64%`.
   - **Florida (`12086` Miami-Dade, 2025):** Raw DOR SDF ZIP (`SDF23F202601.csv`) contains 125,117 total rows (79,885 in `SALE_YR=2025`; dominant qualifying codes `('004','01')` = 15,329, `('001','01')` = 11,438, `('008','01')` = 854). V9 `property_sales.parquet` publishes `28,072` qualifying residential sales (`27,887` `arms_length` + `185` `unknown`), median `$560,000` (with `roll_year_sales_file`, `latest_covered_year`, `records_not_redistributed`).
   - **Maryland (`24031` Montgomery, 2025/2026):** Raw `md_sdat_parcels` (`JURSCODE='MONT'`) holds 348,637 parcels; residential usable sales = `8,655`, median `$634,500`, `$364.15/sqft`, turnover `2.82%`, and residential parcel median assessed value (`2026`) = `$565,700` exact (`last_sale_per_parcel`, `latest_covered_year`, `records_not_redistributed`).
   - **New Jersey (`34013` Essex, 2024/2026):** Raw `nj_modiv_parcels` Essex subset has **178,089** total rows, with **147,961** `PROP_CLASS='2'` parcels having `NET_VALUE > 0` and exact median **`$430,600.0`** — matching V9 `property_parcels.parquet` (`178,089` total, `147,961` positive assessed, median `$430,600.0`) and published `property_median_assessed_value` (`$430,600`) to the exact count and dollar; 2024 qualifying residential sales = `5,600`, median `$620,000`, turnover `3.78%`.
   - **NYC (`36061` Manhattan, 2025/2026):** Raw `nyc_dcp_pluto` (`borocode=1`) holds **42,550** tax lots — matching V9 `property_parcels.parquet` (`42,550`) identically. Filtering residential parcels with `assessed_total > 0` (`32,546` of `32,637` residential lots) yields median **`$1,378,125`**, matching published `property_median_assessed_value` identically (`turnover` intentionally `null` per condo lot rule). Usable 2025 residential sales = `11,524`, median `$1,165,000`, `$1,969.99/sqft`.

2. **Transfer Classification, Censoring, PR & CT Consistency, and Historical `as_of` Disclosure Verification:**
   - **Transfer classifications:** `dc` (`arms_length`: 112,056), `fl` (`arms_length`: 690,826; `unknown`: 7,483), while roll-only/deed-code-limited jurisdictions (`md`, `nj`, `nyc`) preserve `transfer_type = 'unknown'` and are never coerced to `arms_length`.
   - **Censoring flags:** Zero `unrecognized_censoring_code` rows across core `observations.parquet` (`2,462` `top_coded`, `381` `bottom_coded`) and `small_area` (`97,060` `top_coded`, `36,817` `bottom_coded`).
   - **Connecticut & Puerto Rico coverage:** Core and small-area tables cleanly retain both CT legacy counties (`09001..09015`) and CT planning regions (`09110..09190`). Puerto Rico (`state_fips='72'`) is covered in `small_area_geographies` (940 ZCTAs, 1,926 tracts, 5,149 block groups, 575 places, 1,878 county subdivisions) and `small_area_relationships` (957 ZCTA-to-county, 1,460 tract-to-tract).
   - **Historical `available_from` audit:** `property_fl` carries `available_from = 2026-12-03` (`476` rows), whereas `property_dc` (372), `property_md` (300), `property_nj` (242), and `property_nyc` (370) carry `available_from = NULL`, and `fhfa_hpi` master (`96,258` rows) + `fhfa_hpi_tract`/`fhfa_hpi_zip3` releases also carry `available_from = NULL`. Frontend `/parcels/` and `/transactions/` now surface explicit `as_of` limitation notices alongside existing `/zcta/`, `/tracts/`, `/explore/`, and `/reports/` disclosures.


---

## V12 Independent Verification, CT Collision Audit & Coverage Contracts (`5e94931` / `snap-8b62cf97eecf1956`)

- **Pinned Backend Revision:** `alex/nationwide-backend` commit `5e94931`
- **Pinned Snapshot:** `snap-8b62cf97eecf1956` (`v12/`, `transform_version: 12`, `built_at: 2026-12-08T00:14:39.639448+00:00`)

### 1. Illinois Statewide PTAX-203 Declarations Reconciliation (`il`)

- **Raw Source Artifact:** `il_ptax_declarations/il_ptax_declarations_2026-12/f5e1...csv.gz` (`32.68 MB`, `1,518,030` declarations; statewide excluding Cook County, `101` counties covered).
- **V12 `property_sales.parquet` (`grp='il'`) Disposition Breakdown:**
  - Usable transactions: `1,166,497` (`1,026,754` residential)
  - Excluded non-market: `196,279`
  - Excluded multi-parcel: `130,821`
  - Excluded nominal price: `10,858`
  - Excluded missing price: `4,799`
- **Representative County Reconciliation (2025 Residential Single-Parcel `>=$1k`):**
  - **DuPage County (`17043`):** Raw CSV contains `143,428` total rows (`12,804` in `2025`, `11,881` residential `line_8_current_use='B'`, `11,520` single-parcel `>=$1k`). V12 usable residential = `10,906` (+ `539` non-market, `422` multi-parcel, `1` missing price), median sale price **`$406,955.0`**.
  - **Lake County (`17097`):** `8,470` usable residential transactions in `2025`, median sale price **`$381,500.0`**.
  - **Flags & Availability:** `['available_from_retrieval', 'county_filing_onset', 'records_not_redistributed']`, `available_from: 2026-12-08`.

### 2. Connecticut Synthetic `parcel_id` Collision Audit (`ct_opm_sales`)

- **Implementation Inspected:** `pipelines/property/sources.py:565` (`"parcel_id": f"{ly}-{serial}", "transaction_id": f"{town}|{ly}|{serial}"`) and `pipelines/property/build.py:203-207`.
- **Measured Collision Profile in V12 (`1,188,996` CT rows):**
  - Unique `transaction_id`: `1,188,996` (`0` duplicates).
  - Unique `parcel_id`: `111,868` (`0` blank).
  - Because OPM `serialnumber` restarts per town per list year (`40001..`), omitting `town` from synthetic `parcel_id` causes `parcel_id` to collide across up to **`150` towns statewide** (e.g., `'2004-40024'`: `150` towns; `'2004-40017'`: `149` towns) and creates **`202,367` distinct `(county_fips, parcel_id)` intra-planning-region collision pairs** (up to `33` towns sharing a single `(county_fips, parcel_id)` such as `('09110', '2004-40017')`).
- **Impact Assessment & Mitigation:**
  - `pipelines/property/build.py:203` `d2` deduplicates partitioned by `(county_fips, jurisdiction, parcel_id, sale_date, sale_price)` where `jurisdiction = "ct_town_" + town`, preventing cross-town false deduplication in transaction counts; `docs/nationwide/ct-dedup-audit.md` (`5d89078`) bounds residual intra-town multi-parcel undercounting (`<= 2.5%` upper bound / `~0.2%` plausible / `<= 1%` median delta).
  - **Confirmed Backend Defect for Downstream Indexing:** Any future parcel-level join or index keyed by `(county_fips, parcel_id)` instead of `transaction_id` will conflate up to `33` unrelated properties. Backend should prefix town (`f"{town}|{ly}-{serial}"`) or set `parcel_id = null` for town-scoped list-year serials.

### 3. Retrieval-Date `available_from`, Coverage Denominators & Jurisdiction Registry

- **Strict Historical `as_of` Filtering (`county/17043/profile`):**
  - `as_of=2026-12-06` (`45.9 ms`): excludes `fema_nri` (`available_from = 2026-12-07`) and `property_records` (`2026-12-08`).
  - `as_of=2026-12-08` (`28.1 ms`): includes both `fema_nri` and `property_records`.
- **`/api/v1/coverage/transactions` (`41.5 ms`, `80.8 KiB`):**
  - `252 / 3,144` aligned counties (`8.02%`), partitioned explicitly by `evidence_level` (`transaction_records: 186`, `latest_sale_records: 66`) and `by_history` (`full: 118`, `last_sale_per_parcel: 66`, `roll_year_sales_file: 67`, `rolling_window: 1`).
  - Nationwide denominators: resident population `341,784,857`, housing units `143,775,355`, HMDA home-purchase loan originations proxy (`661,577 / 3,039,681` = `21.76%`, explicitly labeled as financed-purchase proxy excluding all-cash sales).
- **`/api/v1/coverage/jurisdictions` (`41.3 ms`, `22.4 KiB`):**
  - All `51` jurisdictions (50 states + DC): `status` (`integrated_statewide: 7`, `integrated_partial: 4`, `candidate: 5`, `blocked: 2`, `nondisclosure: 11`, `not_surveyed: 22`) and `disclosure` (`full: 39`, `nondisclosure: 11`, `partial: 1`), exposing licensing/redistribution status, evidence level, historical depth, cadence, and commercial cost exclusions.

### 4. Baseline Endpoint Latency Sample (`snap-8b62cf97eecf1956`, Local Loopback)

- `/api/v1/health`: `227.8 ms`
- `/api/v1/coverage/transactions`: `41.5 ms` (`80.8 KiB`)
- `/api/v1/coverage/jurisdictions`: `41.3 ms` (`22.4 KiB`)
- `/api/v1/parcels/status`: `473.4 ms` (`92.3 KiB`)
- `/api/v1/parcels/transactions/summary?county=17043`: `28.0 ms`
- `/api/v1/small-areas/geographies/county/17043/profile?as_of=2026-12-06`: `45.9 ms`
- `/api/v1/small-areas/geographies/county/17043/profile?as_of=2026-12-08`: `28.1 ms`
- `/api/v1/small-areas/boundaries/county`: `7.1 ms` (`1479.0 KiB`)
- `/api/v1/small-areas/geographies` (map county ACS): `132.0 ms` (`150.9 KiB`)


---

## V12 Release-Readiness Audit (`alex/integration-v12`, `snap-8b62cf97eecf1956`)

### 1. Exhaustive Audit of All 437 API Sweep Requests (`scripts/sweep.py`)

Verified against `snap-8b62cf97eecf1956` (`200`: `296`, `403`: `13`, `404`: `125`, `422`: `3`, `failures`: `[]`):

- **13 HTTP `403` responses (intentional policy & privacy gates):**
  - `10x` `owner_approval_pending` (`/intelligence/expansion/{events,event-study,summary,power}`): research-only corporate expansion endpoints blocked until owner decision.
  - `1x` `out_of_approved_scope` (`/intelligence/school-districts/premium-analysis`): intentionally blocks school-boundary home-value premium output.
  - `2x` `records_not_served` (`/parcels/search`, `/transactions`): intentionally blocks record-level dissemination (`serve_records: false` in `configs/property_sources.yaml`).
- **3 HTTP `422` responses (intentional schema validation):**
  - `3x` `invalid_request` (`/geographies/region/3/risk` across `as_of=None`, `2023-06-30`, `2019-01-01`): `backend/app/api/risk.py:27` restricts `geo_type` to `Literal["nation", "state", "county", "metro"]` because FHFA quarterly repeat-sales indexes are not published for Census regions.
- **125 HTTP `404` responses (17 baseline `as_of=None` + 108 strict look-ahead cutoffs):**
  - `4x` `no_forecasts` (`as_of=None`): `county:48453`, `county:51019`, `region:3`, `school_district_unified:4800001` are outside forecast target scopes (`nation`, `state`, `metro`).
  - `4x` `no_school_crosswalk` (`as_of=None`): `/intelligence/school-districts/in-market` (`county:48453`, `county:51019`, `metro:12420`, `metro:19100`) — NCES EDGE crosswalk awaits owner decision P2 D1.
  - `1x` `no_property_data` (`as_of=None`): `/transactions/summary` for Travis County TX (`48453`, non-disclosure state).
  - `2x` `no_data` (`county/{48453,51019}/risk`, `as_of=None`): `/risk` requires >= 8 quarters of FHFA **quarterly** HPI (`nation`, `state`, `metro` only; counties only have annual FHFA HPI).
  - `4x` `no_data` (`region/3/{migration,series,signals}` and `school_district_unified/4800001/signals`, `as_of=None`): series families not published at Census-region or school-district granularity.
  - Remaining `108` `404`s occur strictly under historical `as_of` (`2019-01-01`, `2023-06-30`): `forecasts_postdate_as_of` (`18x`), `no_common_release` (`3x`), and `no_data` (`87x`) where strict `available_from <= as_of` excludes post-cutoff releases and undated master files. Zero hidden broken routes.

### 2. Required Backend Fixes & CT Safeguards for Claude

- **CT OPM `parcel_id` Defect (`pipelines/property/sources.py:565`):**
  - While `transaction_id` (`f"{town}|{ly}|{serial}"`) is unique across all `1,188,996` CT rows (`d2` deduplication in `pipelines/property/build.py:203` also partitions by `jurisdiction = "ct_town_" + town`), `ct_sales` still emits `"parcel_id": f"{ly}-{serial}"` without `town`. This creates `202,367` distinct `(county_fips, parcel_id)` intra-planning-region collision pairs (up to `150` towns sharing a single ID statewide). Note that V13 commit `eb7dd02` verified `(county_fips, transaction_id, parcel_id)` uniqueness rather than fixing `parcel_id` in `ct_sales`.
  - **Required backend correction:** Emit `"parcel_id": None` (no assessor APN in OPM CSV) or `"parcel_id": f"{town}|{ly}|{serial}"` (town-prefixed synthetic key) before introducing any parcel-indexed lookup, repeat-sales link, or holding-period join on `property_sales`.
  - **Frontend safeguard implemented:** Added `hasPersistentParcelId: false`, `isSyntheticSaleIdentifier()`, and `describePropertyIdentifier()` in `frontend/src/lib/propertyAdapters.ts`, wired into `/parcels/` and `/transactions/` so synthetic list-year/serial and pipe-delimited keys are explicitly flagged and never linked as canonical APNs.

### 3. Independent Review of V13 Adams County CO (`eb7dd02`, Read-Only)

- **Raw Source Inspection (`/Users/alexpark/Projects/RE-Nationwide-Backend/data/raw/adams_county_{sales,values}`):**
  - `adams_county_values`: `954,455` rows across `190,891` unique `ACCOUNTNO`s (`5.0` tax-district rows per account); only `2` accounts have conflicting `ACCTTYPE`.
  - `adams_county_sales`: `771,850` rows, `771,848` uniquely matched, `0` unmatched, `2` conflicting (`ACCTTYPE = None` via `generic_lookup`).
  - **Confirmed Multi-Parcel Fix in `eb7dd02`:** `build.py` `d1` now partitions by `(county_fips, transaction_id, parcel_id)` + `txn_parcels > 1`, properly retaining and classifying `14,402` shared `recptno` receipts (`170,774` rows, `22.1%` of input rows) as `excluded_multi_parcel` instead of collapsing them to one row carrying combined price.
- **Methodology Caveats & Open Risks for Claude:**
  1. **Current-Use Back-Classification:** `ACCTTYPE` contains `Residential` (`848,755` / `88.9%` of rows) and non-residential classes, with **no Vacant Land class**. Unimproved residential-zoned lots developed later are back-classified as `residential=True` in historical years.
  2. **Documentary-Fee Failures (`12,061` residential non-excluded-deed rows `>= $500`) & Missing Fiduciary Deed Exclusions:** Post-2020 samples show valid partial-interest conveyances (`salep=$850k, docfee=$42.50`), assumed-encumbrance exclusions (`$500k, docfee=$43.00`), and statutory exemptions (`docfee=0.0`), while fiduciary/corrective deeds (`PRD`: `14,648` rows, `BS`: `5,654`, `TRD`: `295`, `CD`: `314`, `GD`: `305`, `DAF`: `177`, `ASN`: `72`) are absent from `non_market: [QC, PTD, SHD, TTD, DTH, AFF, MRG, ORD]`. Also note C.R.S. § 39-13-102 exempts `<= $500` (`min_price: 500` tests `>= 500`, immaterial since `< $1,000` is excluded as `nominal_price`).

### 4. Controlled Endpoint Latency Benchmark (`snap-8b62cf97eecf1956`, 1 Cold + 7 Warm)

- **First-request snapshot open overhead (`Store.get()`):** `90.21 ms` -> first HTTP request `nation/1/profile`: `154.6 ms` cold, `30.7 ms` warm p50 (`35.3 ms` p95, `192.9 KiB`).
- **Core Profiles (`/geographies/{type}/{id}/profile`):**
  - `state/48/profile`: `31.5 ms` cold / `26.0 ms` p50 / `26.8 ms` p95 (`207.8 KiB`)
  - `metro/12420/profile`: `27.5 ms` cold / `25.7 ms` p50 / `26.5 ms` p95 (`170.2 KiB`)
  - `county/48453/profile`: `31.2 ms` cold / `25.7 ms` p50 / `29.9 ms` p95 (`211.4 KiB`)
  - `county/17043/profile`: `31.3 ms` cold / `25.9 ms` p50 / `27.3 ms` p95 (`212.2 KiB`; with `?as_of=2026-12-08`: `43.6 ms` cold / `27.2 ms` p50 / `31.4 ms` p95)
  - `county/09110/profile`: `26.1 ms` cold / `25.0 ms` p50 / `26.5 ms` p95 (`181.0 KiB`)
  - **DuckDB vs Serialization Attribution (`county:17043`, `362` rows):** DuckDB query `12.8 ms` cold / `10.3 ms` warm p50; Python `rows()` + JSON serialization ~`15.6 ms`.
- **Small-Area Contrast:**
  - `/small-areas/tract/17031010100`: `163.2 ms` cold (`96.6 ms` SQL) / `118.6 ms` HTTP p50 (`66.7 ms` SQL) / `121.7 ms` p95 (`52.9 KiB`) — driven by multi-file hive scan ordered by `(metric_code, geo_id)` across ~85k tracts plus small-area provenance/hierarchy formatting (`~52 ms`).
  - `/small-areas/zcta/78701`: `93.6 ms` cold (`63.6 ms` SQL) / `76.5 ms` HTTP p50 (`47.7 ms` SQL) / `79.6 ms` p95 (`43.8 KiB`).
