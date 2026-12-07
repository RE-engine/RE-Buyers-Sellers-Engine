# Market index validation (2026-12-06)

**Result: the indices are descriptive, not predictive. None beats a simple price-momentum baseline at ranking
metros by their house-price change over the next 9 months.** Keep them labeled experimental and never present
them as price forecasts.

Produced by `uv run python scripts/validate_indices.py --json docs/research/index-validation.json` on snapshot
`snap-53e41776cc505032`, index version 1. The raw output is in [index-validation.json](index-validation.json).

## Design

- **Origins.** June 30 of each year from 2015 to 2025. At each origin the indices are rebuilt with `as_of` =
  origin, so every input was available by then (strict `available_from`). FHFA has no verified availability date,
  so no FHFA value enters an as-of index; the outcome cannot leak into the score.
- **Outcome.** 386 metros (2023 delineation). Log change of the FHFA all-transactions index from the origin quarter
  to three quarters later: 9 months, under the 12-month limit. It uses today's revised FHFA history (flag
  `revised_vintage_values`).
- **Statistic.** Spearman rank correlation across metros at each origin. Across origins: the mean, with a t
  interval over origins (the independent units).
- **Baselines.**
  - Momentum: the trailing four-quarter change at the latest quarter FHFA would have published by the origin.
    It uses revised values, which flatters it.
  - Population growth alone.
  - No skill: a correlation of zero.

## Results (mean Spearman across origins, 95% interval)

| Score | Mean | 95% CI | Origins |
|---|---|---|---|
| Momentum baseline | 0.431 | 0.300 to 0.562 | 11 |
| Buyer demand index | 0.160 | −0.073 to 0.394 | 8 |
| Supply-demand imbalance | 0.209 | −0.003 to 0.422 | 6 |
| Migration momentum | 0.139 | −0.022 to 0.301 | 9 |
| Population growth baseline | 0.189 | −0.031 to 0.409 | 9 |
| Opportunity | 0.188 | (one origin) | 1 |

Paired difference from momentum, same origins:

| Index | Mean | 95% CI |
|---|---|---|
| Buyer demand | −0.197 | −0.365 to −0.028 |
| Supply-demand imbalance | −0.221 | −0.318 to −0.123 |
| Migration momentum | −0.245 | −0.377 to −0.113 |

### Weighting comparison (added 2026-12-06, snapshot `snap-ad524afffd000e96`)

Is equal weighting the weakness? Each index's components were also combined three other ways, on the same metros
and origins:

- **PCA:** first principal component of that origin's component ranks. This is unsupervised and uses no outcome.
- **Validated:** ridge weights fitted only on earlier origins whose outcome had been published by the origin.
- **Each component alone.**

| Index | Equal | PCA | Validated | Best single component | Worst single component |
|---|---|---|---|---|---|
| Buyer demand | 0.161 (8) | 0.165 (8) | 0.061 (4) | population growth 0.157 | employment growth 0.097 |
| Supply-demand imbalance | 0.209 (6) | 0.163 (6) | 0.288 (3; CI −0.63 to 1.21) | population change per permit 0.227 | vacancy rate −0.101 (1 origin) |
| Migration momentum | 0.139 (9) | 0.157 (9) | 0.139 (5) | domestic migration 0.254 (CI 0.047 to 0.461) | international migration −0.103 (CI −0.159 to −0.048) |

Mean Spearman, with the number of origins in parentheses.

- **Buyer demand:** the weakness is in the inputs, not the weights. No combination comes near momentum (0.43), and
  weights fitted on past origins did worse out of sample than equal weights.
- **Migration momentum:**
  - International migration ranks are *negatively* associated with later price change. Gateway metros with high
    international inflows appreciated more slowly.
  - Domestic migration alone does better than the index, and its interval excludes zero.
  - Changing the index would make a descriptive measure ("where are people moving?") answer a predictive question
    (prices). That choice belongs to the owner (owner decisions, item 13). The definition is unchanged; the API
    states the limitation.
- **Equal weights stay.** None of the alternatives is better with an interval that excludes the equal-weight
  value, and the validated weights rest on 3–5 origins.

Per origin (buyer demand / momentum):

| Origin | Buyer demand | Momentum |
|---|---|---|
| 2018 | 0.387 | 0.486 |
| 2019 | 0.216 | 0.432 |
| 2020 | 0.339 | 0.528 |
| 2021 | 0.612 | 0.555 |
| 2022 | 0.118 | 0.050 |
| 2023 | −0.070 | 0.226 |
| 2024 | −0.159 | 0.247 |
| 2025 | −0.159 | 0.333 |

## Reading

- Demand-side indices were positively related to later price growth through 2021: the pandemic migration years.
- From 2023 their relation turned negative. The fast-growing, high-permit metros (Austin is one) saw falling
  prices while their population and jobs kept growing.
- Price momentum was the more reliable short-run predictor in every year except 2021 and 2022, even allowing that
  revised data flatter it.
- Supply-demand imbalance and opportunity have few usable origins:
  - Their ACS components are absent in metro as-of views before September 2024, when ACS first used the 2023
    delineation.
  - The opportunity ranking has one origin (2025), so it is untested.
- The indices do what they are built for: describe where demand, supply, affordability and risk stand relative to
  other areas. They are not price predictions. The forecasting module stays the place for price forecasts, with
  its walk-forward validation and significance gate.

## Limits of this check

- Outcomes and the momentum baseline use revised FHFA values. A real-time evaluation needs the FHFA vintage
  archive, which accrues from 2026-12 (owner item 10).
- Eight origins is few. The intervals use origins as the independent units and are wide.
- Only metros are tested. FHFA county indexes are annual, which would need a 12-month horizon, at the limit.
