# Nationwide API contract for the frontend (2026-12-07, branch `alex/nationwide-backend`)

All routes are **additive**. Every existing route, parameter and response shape is unchanged; the core geography
types stay `nation, state, county, metro, school_district_*`. New types are served only under
`/api/v1/small-areas`. Responses use the existing envelope `{snapshot_id, data, page?, attribution, notes}` and the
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
usability (usage) as separate columns; never as one score. ACS 1-year (`acs1`) rows cover only areas of 65,000+
people; show the 5-year (`acs5`) row as the area's coverage.

## New core metrics (existing routes)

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

## Integration notes for `alex/nationwide-frontend` (read at `b6bea25`, 2026-12-07)

Those pages were committed before this contract. Each degrades safely (an error shows "unavailable"), but these
calls do not reach the data that is now served:

| Page | Calls | Served route |
|---|---|---|
| Tracts | `/geographies?geo_type=tract`, `/geographies/tract/{id}/profile` (core: 422 for small-area types) | `/small-areas/geographies?geo_type=tract&county=…` (or `state`, `q`), `/small-areas/tract/{id}` |
| ZCTA | `/geographies?geo_type=zcta`, `/geographies/zcta/{id}/profile`, `/geographies/zcta/{id}/series` | `/small-areas/geographies?geo_type=zcta&q=…`, `/small-areas/zcta/{id}`, `/small-areas/zcta/{id}/series?metric=…` |
| Map (micro, ZCTA, tract, block group) | `/coverage?geo_type=…` | No polygons are built for small areas; `/small-areas/near` and the `lat`/`lon` in `/small-areas/geographies` support point maps; values from `/small-areas/rankings` |
| Coverage | `/coverage` per metric (core, unchanged) | Add `/coverage/registry` (per source × product × metric × type × vintage) and `/coverage/sources` (category A–E, terms) |
| Parcels, transactions | `/parcels/search`, `/parcels/status`, `/transactions/summary`, `/transactions` | Not served: no source is authorized (N2, N3). 404 is the truthful state; contracts in [parcels-transactions.md](parcels-transactions.md) |
| Rentals, listings | metrics `hud_fmr_2br`, `rdc_active_listing_count` | Not in the catalog: HUD (decision 24) and Realtor.com (decision 18) are gated |

The tract and ZCTA banners cite owner decision 25 as pending; the backend now serves those levels (see
`docs/owner-decisions.md`, row 25). Changing the frontend is Antigravity's work; this backend does not edit it.
