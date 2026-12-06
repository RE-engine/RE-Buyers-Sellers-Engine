# Forecast evaluation (M3 baselines)

Snapshot `snap-c36549462c1d240c`, forecast version 1, run on 2026-12-05. Code: `backend/app/forecasting/`.
Reproduce with `uv run python -m pipelines.build` and then `uv run python -m backend.app.forecasting.run`. Every walk-forward prediction is kept in `forecast_backtests.parquet`, so each metric below can be recomputed.

**No forecast is approved for production.** Every target is experimental until an owner approves it (decision 0001). The API returns every forecast with its validation status, its test metrics and these caveats.

## Targets

| Target | Series | Geographies | Horizons | Origin information |
|---|---|---|---|---|
| `property_value_change` | FHFA purchase-only HPI, seasonally adjusted, quarterly | nation, 51 states, metros whose FHFA title matches OMB 2023 (119 published) | 1–3 quarters after the latest published quarter | first availability = quarter end + 63 days |
| `property_value_change_all_transactions` | FHFA all-transactions HPI, not seasonally adjusted | nation, states, 2023 metros (424 published) | 1–3 quarters | same |
| `population_growth` | Census PEP July 1 population | nation, states, counties, 2023 metros (3,583 published) | 1–5 years | PEP vintage V, with its own series |

Each target is the cumulative growth from the origin level, expressed as a proportion.

**Property-value horizon rule.** The horizon is strictly below 12 months, as requested. With the publication lag, a 3-quarter target ends about 6.9 months after the date its information was available. `ForecastRecord` and the run itself both reject any property-value forecast at 12 months or more.

**Population horizons.** Population horizons of 1–5 years follow decision 0001 (P0). The under-12-month limit applies to property value only.

## Method

**Cases.** A case is one geography, one origin t and one horizon h. Its truth becomes observable at t + h, in the target's period units.
- At origin t, models train only on cases whose truth was observable by t, and intervals are calibrated the same way.
- Feature standardization is fitted on those training rows only.
- Tests show that changing any later truth or feature leaves earlier predictions and intervals bit-identical.

**Population vintages.**
- Origin vintage V supplies the history: that vintage's own series through July 1 of V.
- The truth for year V+h is the first published estimate, from vintage V+h. Later revisions never leak into training or scoring.
- Cases from a 2010-based origin with a 2020-based truth carry the flag `estimates_base_change`.
- Vintages 2011–2015 carry `availability_reposted`, because Census re-posted those files in 2016. Ordering uses the vintage year, not the re-post date.

**FHFA revisions.** FHFA revises its whole history every release, and only the current vintage can be retrieved.
- History and truths are therefore today's revised values, used with first-publication timing. They carry the flag `revised_vintage_values`.
- This flatters accuracy, so the best status these targets can reach is `passes_retrospective_backtest_pending_approval`.
- A real-time evaluation needs archived FHFA releases.

**Models.**

| Model | Forecast |
|---|---|
| `naive` | No change |
| `drift_short` | Mean of the last 4 quarters or 3 years, carried forward |
| `drift_long` | Mean of the last 20 quarters or 5 years |
| `seasonal_naive` | The same quarters one year earlier (FHFA only) |
| `ridge` | Pooled across geographies. Features: last change, short and long means, and the seasonal analog (FHFA) or the last two (PEP). Standardized; λ = 10, fixed in advance and never tuned on test data. |

**Geographic leakage.** `ridge_geo_holdout` is evaluated only. It predicts each geography with a model fitted without that geography, using five folds by stable hash. Its skill matches pooled ridge to within 0.02 on every horizon, so the pooled model does not depend on memorizing a geography's own past.

**Splits.**
- *Selection window:* FHFA origins 2000–2014; PEP vintages 2013–2018. The model is chosen here.
- *Test window:* FHFA origins from 2015 onward (44–46 origins); PEP vintages from 2019 onward. Status is judged on this window only.
- Selection compares eligible models on their common cases. A model is eligible only if it scores at least 80% of the cases naive scores. A more complex model must beat the simpler incumbent's skill by 0.01.

**Intervals.** Empirical 80% intervals come from quantiles of past residuals whose truth was observable at the origin.
- FHFA residuals are scaled by the 20-quarter volatility times √h, grouped as metro or state/nation, using a rolling window of 40 quarters.
- PEP residuals are grouped into three size strata: under 50k, 50k–500k and 500k or more.

**Metrics.** MAE and RMSE are in growth units.
- *Skill* = 1 − MAE / naive MAE, computed on the same cases.
- *MASE* divides by the in-sample mean absolute h-period change. When that scale is zero or missing, MASE is undefined and the reason is given.
- *WAPE* is computed on levels.
- *Directional accuracy* covers cases where both the forecast and the outcome moved.
- *Coverage* and mean interval width are reported for the intervals.

**Status.** Status is assigned by these rules:
- `insufficient_test_origins` if the test window has fewer than 3 origins.
- `baseline_only` if no model beats naive out of sample. The naive forecast is then the one published.
- `poor_calibration` if coverage is more than 10 points from nominal.
- Otherwise `passes_…_pending_approval`.

## Results (test window, all geographies)

| Target | h | Model | Cases / origins | MAE (pp) | Skill vs naive | MASE | Direction | 80% coverage | Width (pp) | Geo-holdout skill | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| property value (PO SA) | 1q | ridge | 5,474 / 46 | 1.15 | 0.396 | 0.70 | 0.85 | 0.780 | 3.8 | 0.396 | passes (retrospective) |
| | 2q | ridge | 5,355 / 45 | 1.90 | 0.466 | 0.64 | 0.89 | 0.755 | 6.1 | 0.465 | passes (retrospective) |
| | 3q | drift_short | 5,236 / 44 | 2.85 | 0.465 | 0.63 | 0.92 | 0.753 | 9.5 | 0.469 | passes (retrospective) |
| property value (AT NSA) | 1q | drift_short | 19,534 / 46 | 1.58 | 0.236 | 0.85 | 0.80 | 0.775 | 5.2 | 0.248 | passes (retrospective) |
| | 2q | drift_short | 19,109 / 45 | 2.30 | 0.353 | 0.78 | 0.87 | 0.782 | 7.5 | 0.367 | passes (retrospective) |
| | 3q | drift_short | 18,684 / 44 | 3.07 | 0.399 | 0.75 | 0.91 | 0.764 | 9.7 | 0.408 | passes (retrospective) |
| population | 1y | drift_short | 14,318 / 4 | 1.28 | 0.107 | 1.89 | 0.68 | 0.667 | 2.3 | 0.124 | poor calibration |
| | 2y | drift_short | 10,727 / 3 | 2.39 | 0.102 | 2.22 | 0.67 | 0.570 | 3.9 | 0.125 | poor calibration |
| | 3y | drift_short | 7,136 / 2 | 3.15 | 0.144 | 2.09 | 0.69 | 0.563 | 5.2 | 0.146 | insufficient test origins |
| | 4y | drift_short | 7,136 / 2 | 3.50 | 0.181 | 1.93 | 0.70 | 0.643 | 7.0 | 0.181 | insufficient test origins |
| | 5y | drift_short | 7,136 / 2 | 3.84 | 0.207 | 1.86 | 0.71 | 0.705 | 9.0 | 0.209 | insufficient test origins |

(pp = percentage points of cumulative growth.)

The "Geo-holdout skill" column is for ridge. Where drift was selected, ridge is shown for comparison.

**By slice.**
- *Property value:* the selected models beat naive in every geography type. Metro skill is 0.36–0.44 (PO) and 0.22–0.38 (AT), against 0.50–0.63 for the nation. Metro coverage is 0.75–0.78.
- *Population:* skill is 0.24–0.49 for large counties and 0.30–0.44 for mid-sized ones, but **only 0.00–0.05 for counties under 50,000**, where drift is no better than no change. Coverage is 0.41–0.75 across all strata, well below 80%.

## Limitations and what would change the status

- **FHFA results are retrospective.** They use revised history. Real-time accuracy needs archived FHFA vintages, which are not collected.
  - The test window includes the 2020–2022 surge and the 2022–2023 rate shock. These are the regimes in which momentum models fail, and the intervals' 75–78% coverage reflects them.
  - The models know nothing about mortgage rates, supply or local economic shocks.
- **Population test evidence is thin.** 2020-based vintages start in 2020, so 3-year drift exists only from vintage 2023. Test origins are therefore 2–4, and the test window is dominated by the 2020 base change and pandemic-era migration.
  - Intervals under-cover by 10–25 points, so they must not be read as 80% ranges.
  - Splicing the 2010-based and 2020-based series, for example with Census intercensal estimates, would lengthen the history. That is an owner decision because it changes the estimates base.
- **Household growth is not evaluated.** It is conditional per decision 0001: ACS 1-year has a 2020 gap and too few comparable annual observations for walk-forward evaluation.
- **No causal claims.** These are statistical extrapolations of a series' own history. They are not appraisals, property-level valuations or investment advice, and no protected characteristic or individual-level data is used.

## Performance

The full run takes 15.8 s wall time with 1.58 GB peak RSS on an Apple-silicon Mac. It produces 407k cases and 45 MB of backtests. Forecast API responses take 5–55 ms against the real snapshot.
