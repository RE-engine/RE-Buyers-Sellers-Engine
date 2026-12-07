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

## Operational note

`TRANSFORM_VERSION` is now 4 (was 3 after the first pass). After this branch is merged, the current snapshot must be rebuilt
(`uv run python -m pipelines.build`, about 80 s here). Until then the API answers 409 `snapshot_not_built`. Ingest
the new sources first:

```
uv run python scripts/ingest.py --source building_permits --source bls_qcew --source freddie_pmms
uv run python -m pipelines.build
uv run python -m backend.app.forecasting.run
uv run python -m backend.app.analytics.segments
```
