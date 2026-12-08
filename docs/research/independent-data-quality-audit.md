# Independent Data Quality & Regional Verification Audit (Phase 21)

**Date:** 2026-12-07  
**Snapshot Audited:** `snap-5fee0f4b1d90352f` (read-only against shared `/Users/alexpark/Projects/RE-Buyers-Sellers-Engine/data`, zero mutations)  
**Author:** Antigravity (Frontend & Independent Data Verification)

---

## 1. Multi-Region Real-Data Spot Audit (Beyond California)

All observations below were directly observed via `GET /api/v1/geographies/{type}/{id}/profile` and `GET /api/v1/map/state`:

| Geography | FIPS / ID | Observations | Gross Rent (ACS B25064) | Real Estate Taxes (ACS B25103) | HMDA 2024 Purchase Loans | Audit Findings |
|---|---|---|---|---|---|---|
| **Alaska (State)** | `state:02` | 195 | `$1,500` (`acs1`, reliable) / `$1,419` (`acs5`, reliable) | `$4,067` (`acs1`, reliable) | 6,562 | Complete; included in `/boundaries/state` (52 features) |
| **Anchorage Municipality, AK** | `county:02020` | 193 | `$1,582` (`acs1`, reliable) / `$1,489` (`acs5`, reliable) | `$5,074` (`acs1`, reliable) | 2,897 | Complete |
| **Hawaii (State)** | `state:15` | 195 | `$2,009` (`acs1`, reliable) / `$1,971` (`acs5`, reliable) | `$2,387` (`acs1`, reliable) | 7,698 | Complete; included in `/boundaries/state` |
| **Honolulu County, HI** | `county:15003` | 193 | `$2,132` (`acs1`, reliable) / `$2,083` (`acs5`, reliable) | `$2,737` (`acs1`, reliable) | 5,351 | Complete |
| **Kalawao County, HI** | `county:15005` | 90 | `$1,271` (`acs5`, `cv:unreliable`) | `null` (not published) | `[]` (absent) | Small-population edge case verified: CV > 30% flagged; HMDA absence matches Kahului-Wailuku metro caveat |
| **New York County, NY** | `county:36061` | 193 | `$2,387` (`acs1`, reliable) / `$2,197` (`acs5`, reliable) | **`10001.0` (`top_coded`, `moe_unavailable`)** | 4,540 | **Cap code verified:** stored as `10001`; UI renders `$10,000+` rather than `$10,001` |
| **Travis County, TX** | `county:48453` | 202 | `$1,747` (`acs1`, reliable) / `$1,744` (`acs5`, reliable) | `$7,577` (`acs1`, reliable) | 12,170 | Complete (includes BLS LAUS sample) |
| **Miami-Dade County, FL** | `county:12086` | 193 | `$2,143` (`acs1`, reliable) / `$1,829` (`acs5`, reliable) | `$4,567` (`acs1`, reliable) | 15,688 | Complete |
| **Cook County, IL** | `county:17031` | 193 | `$1,630` (`acs1`, reliable) / `$1,435` (`acs5`, reliable) | `$6,527` (`acs1`, reliable) | 40,198 | Complete |

---

## 2. Cap-Code, Censoring & Distribution Audit

- **County Gross Rent Distribution (`/api/v1/analytics/distribution?metric=acs_median_gross_rent&geo_type=county`):**  
  `n = 3,182`, `excluded_unreliable = 33`, `excluded_censored = 0`.
- **County Real Estate Taxes Distribution (`/api/v1/analytics/distribution?metric=acs_median_real_estate_taxes&geo_type=county`):**  
  `n = 3,147`, `excluded_unreliable = 25`, **`excluded_censored = 37`**. Verified that 37 top-coded counties (e.g., `36061` at `10001.0`) are excluded from distribution statistics and flagged `top_coded` rather than entering percentiles/means as `$10,001`.
- **County Home Value Distribution (`/api/v1/analytics/distribution?metric=acs_median_home_value&geo_type=county`):**  
  `n = 3,201`, `excluded_unreliable = 16`, `excluded_censored = 0`.

---

## 3. Quality Monitor, Freshness & Undated Releases

From `GET /api/v1/data/quality` (`309.1 ms`) and `GET /api/v1/data/freshness` (`58.2 ms`):

- **Series Quality Summary (`426` total series):** `374 ok`, `7 unavailable`, `7 undated`, `28 unreliable`, `17 incomplete`, `0 stale`.
- **Freshness Summary:** `9 fresh`, `0 stale_period`, `0 refresh_overdue`, `1 missing` (`realtor_inventory`), `0 no_policy`.
- **Undated Releases Excluded from `as_of` Views:**
  - `fhfa_hpi_master` (`availability_basis: unknown`, `96,258` observations)
  - `hmda_2020` (`12` obs), `hmda_2021` (`12` obs), `hmda_2022` (`24` obs)
- **State Map Boundaries (`/api/v1/boundaries/state`):** `52` polygons (`50` states + D.C. + Puerto Rico). All `52` state-level observations are published on `acs_median_gross_rent` (`acs1`, `0` nulls).

---

## 4. Discrepancies & Handoff Notes for Backend (Claude Code)

1. **`/api/v1/data/quality` `restricted.metrics` vs `rdc_*` listing metrics:**  
   `restricted.sources` correctly lists `realtor_inventory` (`owner decision 18`) and `school_districts` (`0004 P2 D1`). However, `restricted.metrics` lists only `net_migration_rate_population` (`status: blocked_pending_owner_decision`), while the 7 `rdc_*` metrics (`rdc_active_listing_count`, etc.) have `observations = 0` and are gated via `realtor_inventory.approved: false` in `configs/catalog.yaml` rather than `status: blocked_pending_owner_decision` in `configs/metrics.yaml`.  
   - **Frontend Mitigation Applied:** `/listings/` checks both `restricted.sources` and `observations === 0` so all 7 listing series are clearly shown as gated pending Decision 18.
   - **Suggested Backend Polish (Optional):** Include `rdc_*` metrics linked to unapproved sources in `restricted.metrics` or mark their catalog status consistently so automated API consumers see all 7 restricted listing codes in one list.
2. **Contiguous-Only Default Bounds in Earlier Map (`MarketMap.tsx`):**  
   Prior V3 `MarketMap.tsx` hardcoded `US_BOUNDS = [-125, 24, -66.5, 49.5]`, omitting Alaska (`02`) and Hawaii (`15`) unless a user zoomed out manually.  
   - **Fixed in Frontend:** Added explicit `Region / Viewport` presets (`All U.S. (AK, HI, Contiguous, PR)`, `Contiguous 48`, `Alaska`, `Hawaii`, `Puerto Rico`) in `geometryScale.ts`, `MarketMap.tsx`, and `/map/`.
3. **Sub-County Geographic Endpoints (`zcta`, `tract`, `micropolitan`, `parcel`):**  
   `v1._parse_geo_list` and `GEO_TYPES` currently reject `zcta`, `tract`, `block_group`, and `micropolitan` pending Owner Decision 25. Frontend pages (`/zcta/`, `/tracts/`, `/parcels/`, `/transactions/`) probe backend capabilities dynamically and present explicit unavailable/readiness panels until backend routes/datasets are promoted.
