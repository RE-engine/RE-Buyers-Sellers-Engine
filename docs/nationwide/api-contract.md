# Nationwide API contract for the frontend (2026-12-07, branch `alex/nationwide-backend`)

All routes are **additive**. Every existing route, parameter and response shape is unchanged; the core geography
types stay `nation, state, county, metro, school_district_*`, plus `region` (transform version 9: the four Census
regions, ids `1` Northeast, `2` Midwest, `3` South, `4` West, the finest level of Census new-home statistics). Other
new types are served only under `/api/v1/small-areas`. Responses use the existing envelope `{snapshot_id, data, page?, attribution, notes}` and the
existing error shape `{"error": {"code", "message", "details"}}`. A snapshot built before transform version 6
answers `409 small_area_not_built` / `409 registry_not_built`; the UI should show "not available in this snapshot".

## Geography types (`SmallType`)

| Type | GEOID width | Nests in | Vintages | Display label |
|---|---|---|---|---|
| `micro` | 5 | — (member counties listed) | `cbsa2023`, older per release | "Micropolitan area" |
| `county_subdivision` | 10 | county | `acs2019`, `acs2024` | "Town / township (county subdivision)" |
| `place` | 7 | state only | `acs<year>` | "City / place" |
| `zcta` | 5 | nothing (overlaps listed) | `census2010`, `census2020` | **"ZCTA (approximates ZIP code)"**, never "ZIP" |
| `zip` | 5 | nothing | `usps_zip` | "ZIP code (USPS, FHFA index only)" |
| `zip3` | 3 | nothing | `usps_zip3` | "3-digit ZIP (FHFA)" |
| `tract` | 11 | county | `census2010`, `census2020` | "Census tract (2020)" / "(2010)" |
| `block_group` | 12 | tract | `census2010`, `census2020` | "Block group" |
| `permit_office` | 8 | state (county from the file; `county` filter allowed) | `bps` | "Permit-issuing jurisdiction (BPS)"; links to place / county subdivision are relationships, not identities |

Core type `census_division` (transform version 10): the nine Census divisions, ids 1 (New England) to 9 (Pacific),
vintage `census`; they nest in regions. FHFA HPI (purchase-only and all-transactions) and every NMDB series are
published for them.

Core type `metro_division` (transform version 10; `GEO_TYPES` of the core routes): a 2023 metropolitan division,
5 digits, vintage `cbsa2023`, display label "Metropolitan division". `GET /geographies/metro_division/{id}` lists its
counties with the parent `cbsa` and `cbsa_title`. Only FHFA NMDB mortgage performance is published for divisions
(33 of them, for example 35614 New York-Jersey City-White Plains); their parent metros have no NMDB value.

GEOIDs are strings with leading zeros; a wrong width answers `422 invalid_geography`. 2010 and 2020 tracts are
different areas: never draw a line across vintages.

## Routes

| Route | Purpose | Key parameters |
|---|---|---|
| `GET /api/v1/small-areas/types` | Type descriptions, vintages, metric counts | — |
| `GET /api/v1/small-areas/geographies` | Search by name or GEOID prefix | `geo_type` (req.), `q`, `state` (2-digit), `county` (5-digit; tract, block group, county subdivision, ZCTA via overlap), `vintage`, `limit` ≤ 1000, `offset` |
| `GET /api/v1/small-areas/near` | Areas whose internal point is within a radius | `geo_type`, `lat`, `lon`, `radius_miles` ≤ 50, `limit` ≤ 100 |
| `GET /api/v1/small-areas/{geo_type}/{geo_id}` | Profile: names by vintage, parents, land area, overlaps, latest value of each metric | `vintage` |
| `GET /api/v1/small-areas/{geo_type}/{geo_id}/series` | One metric's history with provenance | `metric` (req.), `category`, paging |
| `GET /api/v1/small-areas/rankings` | One release, one metric, ranked | `geo_type`, `metric`, `state`, `county`, `release_id`, `vintage`, `include_unreliable` (default false), `order`, paging |
| `GET /api/v1/small-areas/export.csv` | Research export with MOE, flags, lineage | as rankings; block groups need `state` or `county`; ≤ 100,000 rows |
| `GET /api/v1/coverage/registry` | Measured coverage per source × product × metric × type × vintage | `source`, `product` (e.g. `acs1`, `acs5`), `metric`, `geo_type` |
| `GET /api/v1/coverage/sources` | Source register (category A–E, status, terms) | `category`, `status` |
| `GET /api/v1/coverage/transactions` | Counties with transaction-level coverage (recorded sales), by jurisdiction group: `county_fips, state_fips, jurisdiction_group, history, first_year, last_year, years_published, latest_year_sales, tract_statistics`, plus a summary (`counties`, `states`, `county_share`, `by_history`); `409 registry_not_built` before v11 | `state` |
| `GET /api/v1/coverage/jurisdictions` | Per state and DC (v12): `disclosure`, `disclosure_basis`, `status` (integrated_statewide, integrated_partial, candidate, blocked, nondisclosure, not_surveyed), `sources[]` (access, commercial_use, history_from, update_frequency, cost_usd, checked, terms of integrated sources), `next_action`, and `measured` (counties, population_covered, population_share, by_evidence) from the snapshot; `summary` counts, `commercial` options not taken | `status`, `disclosure` |
| `GET /api/v1/parcels/status` | Integrated property jurisdictions, terms as read, cleaning counts, county coverage | — |
| `GET /api/v1/transactions/summary` | Recorded-sale statistics for one area | `geo_type` (`state`, `county`, `tract`), `geo_id`, `since` (date), `residential_only` (counts) |
| `GET /api/v1/parcels/search`, `GET /api/v1/transactions` | Always `403 records_not_served` | — |

### Property routes (transform version 9; `409 property_not_built` before)

Jurisdictions: DC, Florida (67 counties), Maryland, New Jersey, New York City. Prices are actual recorded sale
prices after cleaning; assessments are separate metrics and never fill a price. Not MLS data.

`/parcels/status` → `data.jurisdictions[]`: `group`, `fips` (state), `name`, `parcel_count`, `effective_date`
(retrieval), `input_sales`, `usable`, `usable_residential`, `duplicates`, `excluded_missing_date`,
`excluded_missing_price`, `excluded_nominal_price`, `excluded_non_market`, `excluded_multi_parcel`. Also
`sources[]` (terms URL and quote, attribution, open issues), `gated_sources[]`, `counties[]` (sales read/usable,
first/last sale, history type, parcels), `releases[]`, and `records_served: false`.

`/transactions/summary` → the latest published year as flat fields (`period_label`, `transaction_count`,
`arms_length_count` (null where the source has no arm's-length code), `median_sale_price_usd`, `p25_sale_price_usd`,
`p75_sale_price_usd`, `median_price_per_sqft`, `total_volume_usd` (null below 30 sales), `small_sample_warning`,
`quality_flags`, `source_id`, `release_id`), plus `metrics` (every `property_*` series by year), and
`status_counts_by_year`. With no sales in the period the same keys come back with `transaction_count: 0` and nulls.
`404 no_property_data` outside the jurisdictions; `422 unsupported_filter` for `property_type` (no breakdown is
published) and `arms_length=false` (non-market transfers are never published). Metros and nation: not served (422).

Quality flags to show: `last_sale_per_parcel` (Maryland, New Jersey: the roll keeps each parcel's last sale, so only
the latest complete year is published), `roll_year_sales_file` (Florida: the roll year's sales, month precision), `latest_covered_year` (a roll source
publishes the latest complete year holding at least half the prior year's sales; New Jersey's 2026 roll: 2024),
`below_display_threshold` (a missing reason: under 30 sales), `parcel_count_current_roll` (turnover denominator is
today's roll), `records_not_redistributed`.

### Profile `latest` rows

`metric_code, category, geo_vintage, period_label, period_end, value, moe, unit, observation_type, missing_reason,
quality_flags, release_id, product, available_from`. Flags the UI must surface:

- `cv:reliable | cv:use_caution | cv:unreliable` (ACS CV grade). Grey out or annotate `cv:unreliable`.
- `top_coded`, `bottom_coded` ("$3,500+" style); `unrecognized_censoring_code` (show "not interpretable").
- `moe_approximate` (derived rates); `substituted_area_index` (ZIP3 value is the metro/state index).
- `appraised_value_not_sale_price` (UAD), `index_not_price`, `revised_each_release`, `developmental_index` (FHFA).
- `available_from = null` means no publication evidence: shown, but excluded from any as-of view.

### Rankings

`data = {geo_type, metric, with_value, excluded_unreliable, excluded_censored, rows[]}`; each row has `rank, geo_id,
geo_vintage, name, value, moe, quality_flags, state_fips, county_fips, release_id, period_label`. Show the excluded
counts next to the table and the note that neighbouring ranks are often within the margin of error.

### Coverage registry rows

`source_id, product, metric_code, geo_type, geo_vintage, observations, observations_with_value, geographies, with_value,
first_period_end, last_period_end, latest_release, latest_with_value, latest_values, latest_unreliable, universe,
coverage_share, states_50_dc, puerto_rico, missing_states[], complete, usage{category, credentials, commercial_use,
redistribution, status}`. Display availability (coverage_share), reliability (latest_unreliable / latest_values) and
usability (usage) as separate columns; never as one score. v11 adds `evidence_level` (`transaction_records`, `parcel_roll`,
`loan_records`, `published_aggregate`; also a filter): show transaction coverage apart from aggregate coverage. ACS 1-year (`acs1`) rows cover only areas of 65,000+
people; show the 5-year (`acs5`) row as the area's coverage.

## New core metrics (existing routes)

Census new-home and vacancy indicators (transform version 9), through the core routes:
- `nation` and `region`: `census_new_homes_sold` (NSA, thousands), `census_new_homes_sold_saar`,
  `census_new_homes_for_sale`, `census_new_home_median_price` and `_average_price` (quarterly, price includes land),
  `census_housing_starts`, `census_housing_completions`, `census_housing_under_construction` (each also
  `_single_family`); `nation` only: `census_new_homes_months_supply` (seasonally adjusted).
  Label these **new construction only** (flag `new_construction_only`): never "home sales" or MLS figures.
- `state` (quarterly, 2005 on, with `moe` = 90% margin): `census_rental_vacancy_rate`, `census_homeowner_vacancy_rate`,
  `census_homeownership_rate`. State samples are small: show the margin.
- Property records for state and county (and tracts under `/small-areas`): `property_recorded_sales`,
  `property_median_sale_price`, `property_p10/p25/p75/p90_sale_price`, `property_median_price_per_sqft`,
  `property_turnover_rate`, and the parcel roll `property_residential_parcels`, `property_median_assessed_value`,
  `property_median_year_built`, `property_median_building_sqft` (assessments: never a price).

Permit offices carry `bps_units_total`, `bps_units_single_family` and `bps_units_multifamily_5plus` (annual, flags
`includes_imputation`, `permits_not_completions`).

Available through `/metrics`, `/observations`, `/rankings`, `/map/{geo_type}` and profiles for nation, state,
county and metro (ACS 1- and 5-year): `acs_median_year_built`, `acs_median_owner_costs` (+ `_with_mortgage`,
`_without_mortgage`), `acs_median_contract_rent`, `acs_median_rent_to_income`, `acs_median_housing_costs`,
`acs_average_household_size` (+ `_owner`, `_renter`), `acs_mortgaged_share`, `acs_single_family_detached_share`,
`acs_built_2010_or_later_share`, `acs_rental_vacancy_rate`, `acs_homeowner_vacancy_rate`, and distributions
`acs_vacancy_status_distribution`, `acs_year_built_distribution`, `acs_units_in_structure_distribution`.
FHFA UAD for nation, state and county: `uad_appraisal_count`, `uad_median_appraised_value`, `uad_p25_appraised_value`,
`uad_p75_appraised_value` (category `purchase` or `all_purposes`), `uad_contract_to_appraised_ratio`,
`uad_appraised_below_contract_share` (purchase). Label UAD values "appraised value (not a sale price)".

### Transform version 10 metrics (existing routes)

- **FHFA NMDB** (`source_id` `fhfa_nmdb`), core routes:
  - Quarterly, 2013 on, for `nation`, `region`, `census_division` and `state`:
    - `nmdb_outstanding_mortgages` (thousands) and `nmdb_outstanding_balance` (billion USD).
    - `nmdb_avg_mortgage_payment` and `nmdb_avg_mark_to_market_ltv`; `nmdb_share_ltv_60_or_less` and
      `nmdb_share_ltv_over_100`.
    - `nmdb_avg_outstanding_rate` and the rate-bucket shares: `nmdb_share_rate_below_3`, `_3_to_4`, `_4_to_5`,
      `_5_to_6`, `_6_plus`.
    - `nmdb_avg_credit_score`, `nmdb_avg_loan_age` and `nmdb_share_government_loans`.
  - Quarterly, 2002 on, for those three geography types, 67 `metro`s and 33 `metro_division`s:
    - `nmdb_share_30_89_days_past_due` and `nmdb_share_90_plus_days_past_due`.
    - `nmdb_share_foreclosure_bankruptcy` and `nmdb_share_forbearance`.
  - Annual, 1998 on, with `category` `all`, `purchase` or `refinance`:
    - `nmdb_originations`, `nmdb_origination_volume` and `nmdb_avg_origination_amount`.
    - `nmdb_avg_origination_property_value` (flag `not_sale_price`: label it "value of mortgaged homes at
      origination", never a sale price).
    - `nmdb_avg_origination_ltv`, `_dti`, `_credit_score`, `_rate` and `_payment`, and `nmdb_avg_borrower_age`.
    - `nmdb_first_time_buyer_share` (`purchase` only) and `nmdb_refinance_share` (`all` only).
  - Every row is a 5% sample estimate (flag `nmdb_5pct_sample`). Suppressed cells are null with
    `missing_reason` `suppressed_by_source`.
- **FHFA conforming loan limits** (`fhfa_loan_limits`), `county`, annual 2022 to 2027:
  `fhfa_conforming_loan_limit` (one-unit; the jumbo threshold), and `_2unit`, `_3unit` and `_4unit`. The newest
  period is the coming calendar year (announced in November); label it with its year.
- **LEHD LODES8 workplace jobs** (`lehd_lodes`), annual 2014, 2019 and 2024 (Alaska 2016, Michigan 2021 latest):
  - `lodes_jobs` and `lodes_jobs_by_earnings` (category `earnings_le_1250`, `earnings_1251_3333` or
    `earnings_gt_3333`, monthly earnings) for `state` and `county`, and for tracts under `/small-areas`.
  - `lodes_jobs_by_industry` (category `naics_<sector>`) for `state` and `county` only.
  - Label these "jobs located here", not residents' employment.
- Frontend (Antigravity's files, not changed here): `sourceName()` needs labels for `fhfa_nmdb`,
  `fhfa_loan_limits` and `lehd_lodes`; the metric labels come from `/metrics` (`display_names`).

### Transform version 14 (additive, one tightening)

- **Connecticut `parcel_id` is now null.** The OPM sales file carries no assessor parcel id. The former value was a
  list-year serial number, which identifies a sale record, not a property. `transaction_id` (`town|list_year|serial`)
  stays unique. Do not join Connecticut sales to parcels or link them into repeat sales.
- **New quality flags on `property_*` metrics:**
  - `classified_by_current_use` (Adams County CO): each sale is typed by the account's current use, not its use at the
    time of the sale.
  - `source_data_ends`: the source stopped updating, so only complete calendar years are published.
- **New group `ne_sarpy`:** Sarpy County, Nebraska (31153), latest sale per parcel, public domain. The layer ends in
  October 2025, so it publishes through 2024 with `source_data_ends`. Counts are lower bounds.
- **Feature schema version 2** (`GET /api/v1/features/schema`):
  - New families: transaction_activity, mortgage_activity, rental and environmental_risk.
  - Per feature: inputs (lineage), unit, evidence_level, geo_type and temporal_alignment.
  - Also returns `unavailable_families`, e.g. inventory, which comes from gated listing data.
- **`GET /features/panel` adds `missing[]`.** It lists each feature absent at the as-of date, with a reason:
  `not_yet_published`, `not_published_for_geography` or `not_available_at_as_of`.
- **Model inputs:** the panel writes two flat files in schema version 2:
  - `feature_training.parquet` (as-of quarter-ends);
  - `feature_inference.parquet` (latest as-of).

  Each feature column has a `<feature>__missing` reason column beside it. The files are validated before an atomic
  rename. Drift (PSI against one year earlier) is reported in `panel_backtest.json`.

### Transform version 13 (additive)

- `first_available_from` is never later than `available_from`: an estimated first-release date (period end + a
  publication lag) later than the verified availability of the held file is capped at it (flag
  `first_available_capped`; 3,671 QCEW 2026Q2 county rows in v12).
- `first_available_from` now carries verified original publication dates from `configs/release_calendar.yaml` (flag
  `first_published_calendar`): Census county estimates vintages 2021-2025 and HMDA years 2020-2025. `available_from`
  is unchanged (the strict date of the held file). Use `first_available_from` to place a release in history; use
  `available_from` for exact replay of the held bytes.
- Property group `co_adams` (Adams County, Colorado). Sales dedup: rows sharing one instrument across parcels are
  kept and typed `excluded_multi_parcel` (never collapsed into one row carrying the whole price). `/parcels/status`
  summaries add `duplicate_records` and `duplicate_sales`.
- `/coverage/jurisdictions`: status `no_source_found` (catalog search found nothing; not proof that nothing exists),
  per-state `survey {checked, method, result}`, and top-level `nondisclosure_alternatives` (published indexes,
  appraisals, survey estimates and loan records, each with `is_not`: none is a recorded sale price).
- New research routes (present once `uv run python -m backend.app.forecasting.panel` has run for the snapshot):
  - `GET /api/v1/features/panel?geo_id=&as_of=&feature=`: one county's point-in-time features at the latest
    quarter-end on or before `as_of`: `{feature, family, value, period_end, release_id, known_from, clock}`. Families:
    appreciation, buyer_demand, seller_pressure, affordability, employment_migration. 404 `no_feature_panel` when absent.
  - `GET /api/v1/features/backtest`: research backtest summary (county employment growth two quarters ahead;
    temporal and state-grouped geographic holdouts; Diebold-Mariano against persistence). Not a forecast.

### Transform version 12 (additive)

- `evidence_level` gains `latest_sale_records` (rolls keeping each parcel's latest sale: Maryland, New Jersey,
  Massachusetts, Twin Cities) and `modeled_estimate` (Census population estimates, FEMA NRI). Show them apart from
  `transaction_records`.
- `/coverage/transactions`: each county row adds `evidence_level`, `population`, `housing_units` and
  `hmda_purchase_originations`. `summary.county_universe` is now the aligned county count (3,144: 50 states and DC at
  current county-equivalents). `summary.denominators` gives each measure's period, county count and national total.
  `summary.coverage[measure]` gives `{all, transaction_records, latest_sale_records}` as `{covered, share, unmatched}`
  (null with `state`).
- Property group `il`: Illinois outside Cook, from transfer declarations. Each county starts at its e-filing onset
  (flag `county_filing_onset`).
- Property and FEMA rows now carry `available_from` = the retrieval date (flag `available_from_retrieval`, basis
  `retrieval_date`). They appear in as-of views from that day; before v12 they were excluded from every as-of view.

### Transform version 11 metrics (existing routes)

- **Property** (`property_records`): new jurisdiction groups `cook`, `allegheny`, `ma`, `king`, `mn`, `ct` (names in
  `/parcels/status`). Connecticut is published by planning region (09110-09190), 2007 on; flag
  `incomplete_town_reporting` marks a year missing a town that reports in other years. King County is a rolling window
  (flag `rolling_window_sales_file`).
- **FEMA NRI** (`fema_nri`), `county`, version December 2025: `fema_nri_risk_score`, `fema_nri_expected_annual_loss`
  (USD), `fema_nri_expected_annual_loss_score`, `fema_nri_social_vulnerability_score`,
  `fema_nri_community_resilience_score`, and `fema_nri_hazard_risk_score` (category = hazard).
- **CFPB Mortgage Performance Trends** (`cfpb_mpt`), monthly, `nation`, `state`, `county`, `metro` (cbsa2023):
  `cfpb_mortgages_30_89_days_delinquent_pct`, `cfpb_mortgages_90_plus_days_delinquent_pct`, 2008 on. Only areas with
  1,000+ sampled mortgages are published (about 509 counties, 310 metros); a 5% NMDB sample.
- **LODES origin-destination 2024** (`lehd_lodes`), `state` and `county`: `lodes_resident_workers`,
  `lodes_commuters_outbound`, `lodes_commuters_inbound`, `lodes_live_and_work_in_county`, and the top ten flows
  `lodes_commuters_outbound_to` / `lodes_commuters_inbound_from` (category = the other county's FIPS). Alaska and
  Michigan have no 2024 OD files (flag `od_excludes_ak_mi`).
- **HUD** (`hud_fmr_il`; only when `HUD_API_TOKEN` is set), `county`, fiscal years (Oct-Sep): `hud_fair_market_rent`
  (category `br0`-`br4`), `hud_median_family_income`, `hud_income_limit_4person` (category `extremely_low_30`,
  `very_low_50`, `low_80`).
- **FRED** (`fred`; only when `FRED_API_KEY` is set), `nation`, monthly: `fred_cpi_all_items`,
  `fred_cpi_rent_primary_residence`, `fred_cpi_owners_equivalent_rent`, `fred_fed_funds_rate`, `fred_treasury_10y_rate`.
- Frontend (not changed here): `sourceName()` needs labels for `fema_nri`, `cfpb_mpt`, `hud_fmr_il` and `fred`.

## Integration notes for `alex/nationwide-frontend` (read at `b6bea25`, 2026-12-07)

Those pages were committed before this contract. Each degrades safely (an error shows "unavailable"), but these
calls do not reach the data that is now served:

| Page | Calls | Served route |
|---|---|---|
| Tracts | `/geographies?geo_type=tract`, `/geographies/tract/{id}/profile` (core: 422 for small-area types) | `/small-areas/geographies?geo_type=tract&county=…` (or `state`, `q`), `/small-areas/tract/{id}` |
| ZCTA | `/geographies?geo_type=zcta`, `/geographies/zcta/{id}/profile`, `/geographies/zcta/{id}/series` | `/small-areas/geographies?geo_type=zcta&q=…`, `/small-areas/zcta/{id}`, `/small-areas/zcta/{id}/series?metric=…` |
| Map (micro, ZCTA, tract, block group) | `/coverage?geo_type=…` | No polygons are built for small areas; `/small-areas/near` and the `lat`/`lon` in `/small-areas/geographies` support point maps; values from `/small-areas/rankings` |
| Coverage | `/coverage` per metric (core, unchanged) | Add `/coverage/registry` (per source × product × metric × type × vintage) and `/coverage/sources` (category A–E, terms) |
| Parcels, transactions | `/parcels/search`, `/parcels/status`, `/transactions/summary`, `/transactions` | `/parcels/status` and `/transactions/summary` served for the five jurisdictions (shapes above; `jurisdictions` is the array the page probes). `/parcels/search` and `/transactions` answer `403 records_not_served`: record rows stay local. The page's `property_type` select must stay disabled (422); `arms_length=true` is the only mode |
| Rentals, listings | metrics `hud_fmr_2br`, `rdc_active_listing_count` | Not in the catalog: HUD (decision 24) and Realtor.com (decision 18) are gated |

**Frontend items for transform v9 (not changed here; Antigravity's files).** `sourceName()` in
`frontend/src/lib/format.ts` has no labels for `census_new_residential_sales`, `census_new_residential_construction`,
`census_hvs` and `property_records`, so the overview's data-dates list shows the raw id as a heading; at 320 px the
35-character `census_new_residential_construction` overflows by 10 px and `tests/e2e/a11y.spec.ts` "reflow 320px:
overview" fails on a v9 snapshot (the only failing check of `validate.sh --audit`, 2026-12-07). Suggested labels:
"Census New Residential Sales (new homes)", "Census New Residential Construction", "Census Housing Vacancy Survey",
"Recorded property sales (DC, FL, MD, NJ, NYC)"; or let that heading wrap (`break-words`). `GEO_TYPE_LABEL` needs
`region: "Census region"`.

The tract and ZCTA banners cite owner decision 25 as pending; the backend now serves those levels (see
`docs/owner-decisions.md`, row 25). Changing the frontend is Antigravity's work; this backend does not edit it.

## Freshness statuses (`GET /api/v1/data/freshness`, additive)

`summary` gains `superseded`; each source row gains `superseded_by` and `part_of` (both nullable).
- `superseded`: a renamed source id. `fhfa_conforming_loan_limits` is superseded by `fhfa_loan_limits`; its earlier
  downloads stay in the snapshot as provenance and are not judged. Show it muted, not as a problem.
- `part_of: property_records`: an approved county or state property adapter (for example `fl_dor_sdf`). Its periods are
  judged under `property_records`; the adapter row checks download age only, so it is `fresh` or `refresh_overdue`.
