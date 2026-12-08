# Backend API changes for the frontend (branch `alex/backend-intelligence`, 2026-12-06)

For Antigravity (frontend). **Every change is additive. No existing route, parameter or response field was changed
or removed.** No frontend file was modified on this branch.

## New routes

| Route | Purpose | Contract |
|---|---|---|
| `GET /api/v1/indices` | Index catalog: definitions, components, directions, thresholds | `{version, status: "experimental", data: [{index, label, question, components: [{component, label, definition, direction}] \| combines: [...]}], notes}` |
| `GET /api/v1/indices/{index}?geo_type=county\|metro&state=&min_population=&order=&as_of=&limit=&offset=` | Areas ranked on one index | `Envelope.data = {index, status, geo_type, state, scored, components: [component meta], unavailable_components: {component: reason}, rows: [{rank, of, geo_id, name, score, components_used, sensitivity_range, component_spread, component_scores, population, flags}]}` and `page` |
| `GET /api/v1/geographies/{geo_type}/{geo_id}/indices?as_of=` | Every index for one area | `Envelope.data = {geo_type, geo_id, name, status, population, flags, indices: [{index, label, question, score, rank, of, missing_reason, components_used, components_needed, sensitivity_range, component_spread, components: [{component, direction, value, percentile, period, releases, sources, available_from, unit, flags, ...} \| {component, direction, unavailable}]}]}` |
| `GET /api/v1/data/freshness?checked_on=` | Per-source data freshness | `Envelope.data = {checked_on, summary: {fresh, stale_period, refresh_overdue, missing, no_policy}, sources: [{source_id, status, problems, cadence, latest_period_end, period_age_days, last_retrieved_at, retrieval_age_days, max_period_age_days, max_retrieval_age_days}]}` |

`index` is one of `buyer_demand`, `seller_pressure`, `market_liquidity`, `migration_momentum`, `affordability`,
`supply_demand_imbalance`, `market_risk` or `opportunity`. Errors: 404 `unknown_index`, 404 `no_data`, 422
`invalid_filter`. Details are in [the index spec](../specs/market-indices.md).

## UI requirements if these are shown

- Label every index **"Experimental"**. The validation found that the indices do not predict short-run price change
  better than simple momentum ([validation](../research/index-validation.md)). They must not be shown as forecasts.
- Show `sensitivity_range` (or `component_spread`) beside the score, and the components behind it.
- Show `unavailable_components`. The listing components stay unavailable until owner decision 18.
- Show the `small_population` flag. Consider defaulting `min_population` to 10,000 for county lists.

## New metrics (served by existing routes)

`/metrics`, `/observations`, `/rankings`, `/map`, `/series` and `/export.csv` now also serve:

- `bps_units_total`, `bps_units_single_family`, `bps_units_multifamily_5plus` (Census BPS, counties and metros, annual);
- `qcew_employment`, `qcew_avg_annual_pay`, `qcew_establishments` (BLS QCEW; nation, state, county, metro; annual);
- `pmms_30yr_fixed_rate`, `pmms_15yr_fixed_rate` (Freddie Mac, nation, weekly).

Second pass (same day): the same BPS and QCEW metric codes gain sub-annual rows, told apart by `category`:

- BPS `category = "monthly"` (county and metro, 2000-01 onward; 2015-04 is missing because the Census server refuses
  that file). Annual rows keep `category = ""`. Monthly county values are first-published estimates (flag
  `monthly_county_estimate`) and do not sum exactly to the annual file.
- QCEW `qcew_employment` with `category = "quarterly"` (2014Q1 onward; mean of the three months; not seasonally adjusted:
  compare with the same quarter a year earlier).

Clients that read these metrics should pass `category` or filter on it; a query without it now mixes frequencies.

Display names are in `configs/metrics.yaml`. The `rdc_*` listing metrics are catalogued but have no data until
owner decision 18.

## Index metadata (second pass; additive fields only)

- Every index definition (`/indices`, `/indices/{index}` `data.index`, and each entry of
  `/geographies/{type}/{id}/indices`) gains:
  - `kind: "descriptive_indicator"`;
  - `methodology` (a doc path);
  - `limitations` (strings to show near the score);
  - `validation`, which is one of:
    - `{status: "experimental_evidence", spearman: {mean, ci95, n_origins}, baseline_momentum, difference_from_momentum, weighting_comparison, horizon_months, snapshot_id, document}`;
    - `{status: "not_validated", reason}`;
    - `{status: "not_available"}`.
- `/indices/{index}` `data.coverage`: `{geographies_with_inputs, scored, scored_share, oldest_component_period,
  latest_component_available_from}`.
- UI: if validation is shown, show it as weak evidence. For buyer demand, the mean is 0.16 against 0.43 for
  momentum, with an interval that includes zero.

## Forecast changes (second pass, `FORECAST_VERSION` 6)

- **Population forecasts are no longer published.** Its horizons (1 to 5 years) end 12 months or more after the
  origin period, which breaks the under-12-month policy. It is research-only (`python -m backend.app.forecasting.run
  --target population_growth` writes `research_*` files that the API does not serve). `/forecasts/targets`,
  `/forecasts/evaluations` and geography forecasts no longer return `population_growth`. The target is still defined, so
  a request filtered to it returns an empty page, not `unknown_target`.
- **New target `property_value_change_monthly`:** the national purchase-only index, monthly, at horizons 1, 3, 6 and 9
  (`horizon_unit: "month"`). `horizon_unit` was `"quarter" | "year"` and is now `"month" | "quarter" | "year"`
  (`frontend/src/types/api.ts:273` should widen the union; `plural()` already renders "3 months").
- Every published forecast now satisfies `months_ahead < 12` and target period − origin period < 11.5 months
  (asserted at build time and checked by `scripts/sweep.py` for every target).

## HTTP behaviour (second pass; no body changes)

- API JSON GET responses: `ETag` (weak) and `Cache-Control: no-cache` (was `no-store`). Browsers revalidate and may
  get `304`; `fetch` handles this transparently. Errors, `/health` and operator routes stay `no-store`.
- Every response has `X-Request-ID`. A 500 now has `error.details = {"request_id": …}` (was `null`); show it in a
  support message if useful.
- `429 rate_limited` with `Retry-After` is possible only when the operator sets `RE_RATE_LIMIT_PER_MINUTE` (off by
  default).

## Third pass (Phase 1 corrections; additive)

- **New: `GET /api/v1/screen` and `GET /api/v1/screen.csv`.** Multi-indicator screening: repeated
  `filter=metric[@category]:lt|lte|gt|gte:number` (1–6), `column=`, `sort=metric:asc|desc` (up to 3), `geo_type`,
  `state`, `acs_product`, `reliability`, `as_of`, `limit`, `offset`. Response
  `data = {config, releases, universe, matched, excluded, rows: [{geo_id, name, values: {token: {value, moe,
  reliability, flags} | null}}]}`. Errors 422 `invalid_filter`, `invalid_sort`, `query_too_broad`; 404 `no_data`,
  `unknown_metric`. Contract: [specs/screening.md](../specs/screening.md). Present it as a filter, never a score.
- **New: `GET /api/v1/analytics/distribution?metric=` and `GET /api/v1/analytics/relationship?x=&y=`.** Percentiles,
  histogram, robust outliers; Pearson (95% interval) and Spearman with scatter points. Statistics are `null` with a
  `withheld` reason below 30 geographies. Contract: [specs/analytics.md](../specs/analytics.md).
- **New: `GET /api/v1/data/quality?geo_type=&source=&state=&checked_on=`.** One line per series (latest release of a
  metric × geography type × category × product): `published_rows`, `with_value`, `missing_by_reason`, `graded`,
  `unreliable`, `unreliable_share`, `availability_basis`, `states` (`ok`, `unavailable`, `undated`, `unreliable`,
  `incomplete`, `stale`) and `by_design` (null by the engine's own rule, e.g. IRS gross flows for metros). Also
  `summary`, `thresholds`, `sources` (the freshness rows), `undated_releases` and `restricted: {sources, metrics}`.
- **New: `GET /api/v1/calculators/rent-vs-buy` and `/calculators/seller-proceeds`.** Arithmetic on user inputs only;
  `{kind: "calculator", assumptions, data, notes}`, no snapshot envelope. Market assumptions (appreciation, rent growth,
  investment return) are required; a missing one is 422. Contract: [specs/calculators.md](../specs/calculators.md).
- **New: `GET /api/v1/geographies/{geo_type}/{geo_id}/risk?shock_pct=`.** FHFA drawdown history and stated declines in
  context, for nation, state and metro. 404 under `as_of` (the FHFA master file is undated). Contract:
  [specs/risk.md](../specs/risk.md). Present it as history, never as a probability.

- **`availability_basis`** on every observation row (`/observations`, profiles, compare, migration, series rows,
  exports that use the observation columns): `publication_date` (documented release date), `file_last_modified`,
  `republished_file` (file re-posted after its publication date; the later date governs), `row_release_date` (PMMS
  weekly rows), `source_stated_date` (FHFA county), `retrieval_date` (BLS LAUS; an upper bound) or `unknown`. Optional to show; a tooltip beside "available from" is enough.
- **`excluded_undated_releases`** on the envelope of every JSON GET carrying `as_of`: `[{source_id, release_id,
  availability_basis, observations}]`, the releases no as-of view can include because their availability date is
  unknown (currently FHFA and HMDA files). `null`/absent without `as_of`. Suggested UI: a one-line note under the
  "Data available as of" control when the list is non-empty.
- **Reliability flags on derived ACS rates.** Rates and ratios (homeownership, vacancy, migration shares,
  price-to-income) now carry `cv:reliable|use_caution|unreliable` in `quality_flags` like survey estimates, so the
  existing `reliabilityFromFlags` in `frontend/src/lib/format.ts` grades them with no change. Rankings may now show a
  grade where they showed none.
- **Product precedence is explicit.** When a request omits `product` and an ACS 1-year and 5-year release tie on
  period and availability, the 5-year release is chosen (before, release ids decided; the result was the same on
  current data). School district institutional flags now use the product of the ranking or detail shown, never a mix.
- **Home price momentum** uses one FHFA release per geography; values are unchanged on current data (one release).

## Final release pass (additive)

- **Two metrics** served by every existing route:
  - `acs_median_gross_rent` (B25064). What renters paying cash rent pay, including utilities. Not a market or
    asking rent.
  - `acs_median_real_estate_taxes` (B25103). Owner-reported yearly taxes; not a rate or an assessment.

  ACS 1-year 2021–2025 and 5-year 2020–2024; all geographies the ACS module serves.
- **Cap codes.** Rent "$3,500+" is stored as 3,501 and "under $100" as 99. Taxes "$10,000+" are stored as 10,001
  and "under $200" as 199. These rows carry `top_coded` / `bottom_coded`; display the cap, not the number.
- **`/analytics/distribution` and `/analytics/relationship`** add `excluded_censored`: capped medians are left out
  of every statistic and counted. Before this pass they entered the statistics as if exact (home value and income
  too).
- **Snapshot.** `snap-5fee0f4b1d90352f` (transform version 5, forecast version 6), built from the earlier snapshot
  plus 12 new ACS table releases.

## Operational note

`TRANSFORM_VERSION` is now 5 (4 after the second pass, 3 after the first). After this branch is merged, the current snapshot must be rebuilt
(`uv run python -m pipelines.build`, about 80 s here). Until then the API answers 409 `snapshot_not_built`. Ingest
the new sources first:

```
uv run python scripts/ingest.py --source building_permits --source bls_qcew --source freddie_pmms
uv run python -m pipelines.build
uv run python -m backend.app.forecasting.run
uv run python -m backend.app.analytics.segments
```
