# Market indices (experimental)

Status: **proposed, experimental.** Built 2026-12-06 at the owner's request for buyer demand, seller pressure,
liquidity, migration, affordability, supply-demand imbalance, opportunity and risk measures. This revisits owner
item 13, which recommended no composite score. The indices answer that concern by staying transparent: equal
weights, no fitted parameters, every component and its published value returned, and an experimental label. The
owner still has to approve the scoring policy (item 13) before any release presents them as more than research.

Code: `backend/app/analytics/indices.py` (`INDEX_VERSION` 1), routes in `backend/app/api/indices.py`, tests in
`backend/tests/test_indices.py`.

## Construction

1. **Components.** Each is one published measure, or a ratio of two, for every geography of one type, from
   **one release and period** (the latest with at least 30 geographies available by `as_of`).
   - Metros use the 2023 delineation (`cbsa2023`) and counties the `census` vintage, so all components describe
     the same territory.
   - ACS components use 5-year estimates for counties and 1-year estimates for metros. The exception is the metro
     mover rate, which uses 5-year estimates because the 1-year table covers only 245 metros. Estimates with
     CV > 30% are dropped and counted in `excluded_unreliable`.
2. **Ranks.** Each component becomes an average-rank percentile (0–100) among the geographies that have it,
   oriented by its direction (+1 or −1).
3. **Score.** An index is the mean of its components' percentiles. A geography needs at least max(2, 60% of the
   index's available components); otherwise the score is null with `insufficient_components`.
4. **Opportunity.** The mean of four index scores: buyer demand, supply-demand imbalance, affordability, and
   100 − market risk. At least three of the four are required.
5. **Uncertainty from construction.**
   - `sensitivity_range`: the score with each component left out in turn.
   - `component_spread`: the highest component percentile minus the lowest.

   A wide range means the evidence disagrees. Scores are ranks, so they carry no sampling confidence interval. ACS
   sampling error enters only through the reliability filter.

| Index | Components (direction) |
|---|---|
| buyer_demand | population growth (+), IRS filer net migration (+), QCEW employment growth (+), FHFA price momentum (+), listing pending ratio (+, gated) |
| seller_pressure | vacancy rate (+), permits per 1,000 units (+), price momentum (−), days on market (+, gated), price-cut share (+, gated), inventory growth (+, gated) |
| market_liquidity | HMDA purchase originations per 1,000 owner units (+), ACS mover rate (+), days on market (−, gated), pending ratio (+, gated) |
| migration_momentum | IRS filer net migration (+), PEP domestic migration per 1,000 (+), PEP international migration per 1,000 (+). The three universes are ranked separately, never summed |
| affordability | price-to-income (−), payment-to-income at the latest PMMS 30-year rate, 20% down (−), owner cost burden (−) |
| supply_demand_imbalance | household minus housing-unit growth (+), PEP 3-year population change per unit permitted (+), QCEW jobs added per unit permitted (+), vacancy (−) |
| market_risk | FHFA price volatility (+), price-to-income (+), unemployment (+), employment growth (−), permits per 1,000 units (+) |

"Gated" components use Realtor.com listing data. They take part only once the owner approves that source (owner
decision 18); until then they appear in `unavailable_components`.

## API contract (additive; no existing route changes)

- `GET /api/v1/indices`: definitions, components, directions and thresholds.
- `GET /api/v1/indices/{index}?geo_type=county|metro&state=&min_population=&order=&as_of=&limit=&offset=`: ranked
  rows `{rank, of, geo_id, name, score, components_used, sensitivity_range, component_spread, component_scores,
  population, flags}`, plus `components` (release, period, sources and availability of each component used) and
  `unavailable_components`.
  - Ranks are computed over every scored geography of the type; `state` and `min_population` only filter the rows
    shown.
  - Errors: 404 `unknown_index`, 404 `no_data`, 422 `invalid_filter`.
- `GET /api/v1/geographies/{geo_type}/{geo_id}/indices?as_of=`: every index for one geography, each with its score,
  rank, the component values and percentiles, and the reason any component is missing.

Responses use the standard `Envelope` (`snapshot_id`, `available_as_of`, `attribution`, `data`, `page`, `notes`).
The flag `small_population` marks areas under 10,000 residents (PEP), where the rates behind the score are noisy.

## Point in time

Every component honours the strict `available_from <= as_of` rule. Consequences:

- FHFA has no verified availability date (owner item 9), so price momentum and volatility drop out of every as-of
  view.
- Before September 2024, no ACS release uses the 2023 metro delineation, so as-of metro views before then have
  only the PEP, IRS, QCEW and BPS components.
- The PMMS rate is the latest week available by `as_of`. It is applied to the latest ACS values, which describe an
  earlier period (flag `current_rate_on_latest_acs_values`).

## Validation

See [research/index-validation.md](../research/index-validation.md) for the out-of-sample check against later
price changes and the simple baselines.

## Limits

- Ranks are relative. A top-ranked county can still be weak in absolute terms, and ranks among close values are
  not meaningful.
- Proxy components stand in for listing data until it is approved:
  - liquidity uses mortgage originations and mover rates;
  - seller pressure uses vacancy, new supply and price momentum.
- Equal weights are a transparency choice, not an estimate of importance.
- No index measures school quality, demographics of residents or any protected characteristic. None should be used
  for lending, insurance or targeting decisions.
