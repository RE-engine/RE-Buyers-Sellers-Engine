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
- *Selection window:* cases whose truth period ends before the test window starts: FHFA targets through 2014Q4, PEP truths through vintage 2018. The model and the interval method are chosen here.
  - Before forecast version 5 the window was defined by origin, so origins just before the test window (for example 2014Q4 at three quarters) were scored on truths from inside it. Version 5 leaves those cases out of both windows. No selected model, interval method or status changed on `snap-18ef46a8de0ed31f`.
- *Test window:* FHFA origins from 2015 onward (44–46 origins); PEP vintages from 2019 onward. Status is judged on this window only.
- Selection compares eligible models on their common cases. A model is eligible only if it scores at least 80% of the cases naive scores. A more complex model must beat the simpler incumbent's skill by 0.01.

**Intervals.** Empirical 80% intervals come from quantiles of past residuals whose truth was observable at the origin.
- FHFA residuals are scaled by the 20-quarter volatility times √h, grouped as metro or state/nation, using a rolling window of 40 quarters.
- PEP residuals are grouped into three size strata: under 50k, 50k–500k and 500k or more. Scaling them by each county's own volatility was tried and rejected: it lowered test coverage at one year from 0.67 to 0.54.
- **Known structural breaks.** Population cases that span the Census estimates-base change carry `estimates_base_change`. These are cases with an origin in vintage 2020 or earlier, which is 2010-based, and a truth in vintage 2021 or later, which is 2020-based.
  - Such cases are still forecast and scored, and are reported as the slice `regime=break`.
  - They do not choose the model, calibrate intervals or decide the status (forecast version 3).
  - The reason: the published forecasts start from vintage 2025 and cross no base change until the 2030-based vintages, so those errors describe a different situation.
  - Before version 3 the flag also missed vintage 2020 (the last 2010-based series). That was a bug.
- **Boundary changes that kept the code** (version 4). Census lists four counties whose boundary changed in 2013 while their FIPS codes stayed the same: 51019 Bedford County VA, 02195 Petersburg, 02198 Prince of Wales-Hyder and 02105 Hoonah-Angoon. The list is in `configs/geography_changes.yaml`; the build adds it to `series_breaks` as `boundary_changed`.
  - In the data, each change first appears in PEP vintage 2014. Bedford County's 2012 estimate moves by 5,893 between vintages 2013 and 2014.
  - A population case with an origin on the old boundary and a truth on the new one carries `boundary_change`, a regime flag handled like `estimates_base_change`.
  - That is 20 cases, all from origin 2013, so all in training. The published test metrics did not change at the precision shown below. Population intervals moved by at most 0.00009 in log growth.
  - Coverage by origin shows the effect. Origins 2014–2019 at one year cover 0.75–0.82 and origins 2023–2024 cover 0.74–0.81, but origin 2020 covers 0.30.

**Metrics.** MAE and RMSE are in growth units.
- *Skill* = 1 − MAE / naive MAE, computed on the same cases.
- *MASE* divides by the in-sample mean absolute h-period change. When that scale is zero or missing, MASE is undefined and the reason is given.
- *WAPE* is computed on levels.
- *Directional accuracy* covers cases where both the forecast and the outcome moved.
- *Coverage* and mean interval width are reported for the intervals.
- *Coverage standard error* (`interval_coverage_se`, version 5; `test_interval_coverage_se` in the API). Cases at one origin share shocks, so a binomial error would be far too small. The error is clustered by origin, with Bartlett-weighted autocovariances to lag h − 1 for overlapping horizons. It needs three origins. It is reported only; the status rule is unchanged.

**Significance of skill.** A positive skill can be luck: all geographies at one origin share the same shocks, so thousands of cases may carry the information of a few dozen origins. The engine tests skill with a one-sided Diebold–Mariano test that the model's absolute error is lower than naive's:
- The test runs on the per-origin mean loss differential.
- The variance uses autocovariances to lag h − 1, because h-step forecasts overlap.
- It applies the Harvey–Leybourne–Newbold small-sample correction and a Student t reference with (origins − 1) degrees of freedom.
- It is implemented without SciPy and checked against tabulated quantiles.

The p-value is in every evaluation row (`dm_pvalue_vs_naive`) and in the API as `test_dm_pvalue_vs_naive`.

**Status.** Status is assigned by these rules, on the test window's regular cases (the evaluation slice `status_basis`):
- `insufficient_history` if there are no test cases, and `insufficient_test_origins` if the test window has fewer than 3 origins.
- `baseline_only` if no model beats naive out of sample. The naive forecast is then the one published.
- `skill_not_significant` if the gain is positive but the Diebold–Mariano p-value is 0.05 or more (forecast version 3). The naive forecast is published.
- `poor_calibration` if coverage is more than 10 points from nominal.
- Otherwise `passes_…_pending_approval`.

## Results (test window, cases that decide the status)

Snapshot `snap-18ef46a8de0ed31f`, forecast version 5 (identical to versions 3 and 4 at this precision). For FHFA every test case counts. For population, cases spanning the estimates-base change are excluded here and reported below.

| Target | h | Model | Cases / origins | MAE (pp) | Skill vs naive | DM p | MASE | Direction | 80% coverage ± SE | Width (pp) | Geo-holdout skill | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| property value (PO SA) | 1q | ridge | 5,474 / 46 | 1.15 | 0.396 | < 0.001 | 0.70 | 0.85 | 0.798 ± 0.024 | 4.3 | 0.396 | passes (retrospective) |
| | 2q | ridge | 5,355 / 45 | 1.90 | 0.466 | < 0.001 | 0.64 | 0.89 | 0.755 ± 0.047 | 6.1 | 0.465 | passes (retrospective) |
| | 3q | drift_short | 5,236 / 44 | 2.85 | 0.465 | 0.006 | 0.63 | 0.92 | 0.753 ± 0.075 | 9.5 | 0.469 | passes (retrospective) |
| property value (AT NSA) | 1q | drift_short | 19,534 / 46 | 1.58 | 0.236 | 0.001 | 0.85 | 0.80 | 0.775 ± 0.027 | 5.2 | 0.248 | passes (retrospective) |
| | 2q | drift_short | 19,109 / 45 | 2.30 | 0.353 | 0.006 | 0.78 | 0.87 | 0.782 ± 0.048 | 7.5 | 0.367 | passes (retrospective) |
| | 3q | drift_short | 18,684 / 44 | 3.07 | 0.399 | 0.005 | 0.75 | 0.91 | 0.764 ± 0.068 | 9.7 | 0.408 | passes (retrospective) |
| population | 1y | drift_short | 10,741 / 3 | 0.80 | 0.195 | 0.021 | 1.17 | 0.72 | 0.740 ± 0.047 | 2.1 | 0.221 | passes (thin: 3 origins) |
| | 2y | drift_short | 3,583 / 1 | 1.39 | 0.188 | — | 1.49 | 0.72 | 0.693 | 3.5 | 0.267 | insufficient test origins |
| | 3–5y | — | 0 regular test cases | — | — | — | — | — | — | — | — | insufficient history |

**Population cases across the base change** (slice `regime=break`, test window). These are reported, not used for status:
- At one year: coverage 0.30 and skill 0.01, from 3,577 cases at 1 origin.
- At two years: coverage 0.45 and skill 0.08, from 7,144 cases at 2 origins.

The version 2 table, which mixed these cases in, showed 0.67 and 0.57 coverage and `poor_calibration`.

(pp = percentage points of cumulative growth. ± is the coverage standard error clustered by origin.)

**Calibration reading (version 5).** FHFA coverage at two and three quarters is 0.75–0.78, below the nominal 0.80 but within about one clustered standard error of it. Adaptive intervals with γ = 0.05, 0.25 and 0.5 were rechecked. At one quarter γ = 0.25 still scores best on the selection window. At two and three quarters the selection window prefers the empirical method, and the test window agrees: adaptive intervals there cover 0.75–0.80 but, because their feedback arrives h quarters late, they widen enough to raise the mean interval score by 7–59%. The empirical method stays. Population at one year covers 0.74 ± 0.05 on 3 origins.

The "Geo-holdout skill" column is for ridge. Where drift was selected, ridge is shown for comparison.

**By slice.**
- *Property value:* the selected models beat naive in every geography type. Metro skill is 0.36–0.44 (PO) and 0.22–0.38 (AT), against 0.50–0.63 for the nation. Metro coverage is 0.75–0.78.
- *Population:* skill is 0.24–0.49 for large counties and 0.30–0.44 for mid-sized ones, but **only 0.00–0.05 for counties under 50,000**, where drift is no better than no change. Coverage is 0.41–0.75 across all strata, well below 80%.

## Limitations and what would change the status

- **FHFA results are retrospective.** They use revised history. Real-time accuracy needs archived FHFA vintages, which are not collected.
  - The test window includes the 2020–2022 surge and the 2022–2023 rate shock. These are the regimes in which momentum models fail, and the intervals' 75–78% coverage reflects them.
  - The models know nothing about mortgage rates, supply or local economic shocks.
- **Population test evidence is thin.** 2020-based vintages start in 2020, so 3-year drift exists only from vintage 2023.
  - The one-year pass rests on 3 regular test origins (2019, 2023 and 2024). With 2 degrees of freedom the test is weak, so the pass should be read as "not contradicted", not as "established".
  - The two-to-five-year horizons have one or no regular test origin, and stay unjudged until later vintages arrive.
  - Splicing the 2010-based and 2020-based series, for example with Census intercensal estimates, would lengthen the history. That is an owner decision because it changes the estimates base.
- **No causal claims.** These are statistical extrapolations of a series' own history. They are not appraisals, property-level valuations or investment advice, and no protected characteristic or individual-level data is used.

### Household growth feasibility

A feasibility check on `snap-da9a5540c59292e0` found positive ACS 1-year household totals with known availability for all 52 state-level areas in 2018–2019 and 2021–2025. The 2020 gap splits those runs. Within the newer run, we compared no change from the origin level with repeating the last observed annual growth rate. Each case required a prior-year release available at the origin and an observed outcome published afterward. No five-year survey products were used.

| Horizon | Distinct origins | State-period cases | No-change MAE (percentage points) | Last-growth MAE (percentage points) |
|---|---:|---:|---:|---:|
| 1 year | 3 | 156 | 1.157 | 0.999 |
| 2 years | 2 | 104 | 2.147 | 1.845 |
| 3 years | 1 | 52 | 3.270 | 3.625 |
| 4–5 years | 0 | 0 | — | — |

These errors are descriptive. The three one-year origins cannot support separate model selection, interval calibration, and a test window with at least three origins. More state rows do not add independent calendar origins. Counties and metros also require geography checks. Keep the target out of the forecast API and UI until comparable history supports validation.
## Performance

The full run takes 25 s wall time with 1.63 GB peak RSS on an Apple M2 (version 5, three targets, three interval methods, the Diebold–Mariano tests and ledger scoring). It produces 407k cases. Forecast API responses take 5–55 ms against the real snapshot.
