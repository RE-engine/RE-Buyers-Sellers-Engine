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

Display names are in `configs/metrics.yaml`. The `rdc_*` listing metrics are catalogued but have no data until
owner decision 18.

## Operational note

`TRANSFORM_VERSION` is now 3. After this branch is merged, the current snapshot must be rebuilt
(`uv run python -m pipelines.build`, about 80 s here). Until then the API answers 409 `snapshot_not_built`. Ingest
the new sources first:

```
uv run python scripts/ingest.py --source building_permits --source bls_qcew --source freddie_pmms
uv run python -m pipelines.build
uv run python -m backend.app.forecasting.run
uv run python -m backend.app.analytics.segments
```
