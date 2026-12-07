# Do economic covariates improve metro price forecasts? (2026-12-06, research only)

**Answer: not reliably.** Momentum-only models remain the production choice. No covariate set improves on the
momentum ridge in a pre-registered test window (Diebold–Mariano p ≥ 0.18 everywhere). Some 2024+ holdout gains
appear but do not survive the multiple-comparison and post-hoc caveats below. Nothing here is published.

- Script: `scripts/forecast_research.py`. The specification is in its docstring and was fixed before the first run.
- Results: `forecast-covariates.json` (snapshot `snap-ad524afffd000e96`, transform v4).

## Design

| Item | Choice |
|---|---|
| Target | FHFA all-transactions index (NSA), 386 metros, log change h = 1, 2, 3 quarters after the latest published quarter (at most 6.9 months after the data date) |
| Information date D | first availability of the origin quarter (quarter end + 63 days) |
| Point in time | every covariate value enters only if its own first-availability date is on or before D. Expansion announcements are counted whatever their later status (a cancellation was unknown at D). |
| Models | naive, drift (short, long), ridge on momentum features (production), ridge on momentum + covariates (λ = 10, no tuning), the same with 5 geographic folds, and an ensemble (mean of the two ridges) |
| Leakage controls | walk-forward (training truths observed by the origin); geographic-holdout variant; every model scored on the same rows |
| Statistics | MAE, RMSE, MASE, directional accuracy, skill against naive, mean cross-metro Spearman by origin, Diebold–Mariano by origin (overlap-corrected), 80% empirical interval coverage, region and rate-regime slices |

Covariates:

| Name | Source | Available from |
|---|---|---|
| permit_trend, permit_intensity | BPS monthly metro units (latest 12 months; per 1,000 residents) | Last-Modified within 75 days, else month end + 60 |
| rate_level, rate_change_1y | Freddie Mac PMMS 30-year | week date |
| emp_yoy | QCEW quarterly covered employment, year-over-year | quarter end + 170 days (revised values) |
| pop_growth, net_migration_rate | PEP, latest vintage available at D | vintage file date |
| expansion_jobs_share | announced jobs in the prior 730 days per QCEW job | announcement date |

Sets (A and B pre-specified; R and C added after the first run and labelled `post_hoc`):

| Set | Covariates | Origins | Test window | Holdout |
|---|---|---|---|---|
| A | permit_trend, rates | 2002+ | 2015–2023 | 2024+ |
| B | A + permit_intensity, emp_yoy, population, migration, expansion | 2016+ | 2020–2023 | 2024+ |
| R (post hoc) | rates only | 2002+ | 2015–2023 | 2024+ |
| C (post hoc) | B without permits | 2016+ | 2020–2023 | 2024+ |

## Results (MAE in growth units; DM p-value: covariate model against the momentum ridge, one-sided)

| Set | h | Test: momentum | Test: covariates | DM p | Holdout: momentum | Holdout: covariates | Holdout: ensemble (p vs momentum) |
|---|---|---|---|---|---|---|---|
| A | 1 | 0.0151 | 0.0146 | 0.23 | 0.0167 | 0.0173 | 0.0170 (0.91) |
| A | 3 | 0.0347 | 0.0346 | 0.43 | 0.0225 | 0.0257 | 0.0238 (0.88) |
| B | 1 | 0.0215 | 0.0215 | 0.53 | 0.0164 | 0.0163 | 0.0162 (0.20) |
| B | 2 | 0.0371 | 0.0441 | 0.70 | 0.0192 | 0.0203 | 0.0193 (0.59) |
| B | 3 | 0.0582 | 0.0679 | 0.56 | 0.0255 | 0.0253 | 0.0232 (<0.001) |
| R | 1 | 0.0160 | 0.0157 | 0.18 | 0.0167 | 0.0169 | 0.0168 (0.77) |
| R | 3 | 0.0334 | 0.0335 | 0.52 | 0.0225 | 0.0239 | 0.0230 (0.82) |
| C | 2 | 0.0380 | 0.0441 | 0.72 | 0.0191 | 0.0187 | 0.0185 (0.046) |
| C | 3 | 0.0581 | 0.0623 | 0.57 | 0.0255 | 0.0233 | 0.0227 (0.016) |

The full table, with every model, horizon and window, is in the JSON. Further findings:

- **Rank correlation:**
  - In the 2024+ holdout, sets B and C rank metros better than momentum: mean Spearman 0.26 vs 0.12 for B, and
    0.28 vs 0.12 for C, at h = 3.
  - In the 2020–2023 test windows the rank gain was nil for set B (0.31 vs 0.30) and present for set C (0.38 vs
    0.30), even though set C's MAE was worse.
- **Slices (test window, h = 3):**
  - Covariates helped only when rates were falling: +23% (set A) and +16% (set B).
  - They hurt when rates were rising or stable, and in the Midwest and Northeast.
- **Calibration:**
  - In 2020–2023, 80% intervals covered only 47–67% (sets B and C). Their calibration history (2016–2019) did not
    contain the pandemic price surge.
  - Coverage was 65–77% for the longer sets A and R, and 87–99% in the calmer 2024+ holdout.
- **Coefficients (standardized, before the holdout):**
  - Rate level is consistently negative.
  - Employment growth is negative, a sign that the 2020–2021 surge happened while jobs were collapsing.
  - Expansion jobs share is near zero.
- **Simple beats ridge:** In the longer test windows, drift_short often matched or beat the momentum ridge, for
  example set A at h = 3 (0.0323 vs 0.0347). The production selection rule already picks drift_short for the
  all-transactions target.

## Reading

1. **The pre-registered test is negative.** The covariates add parameters that fit 2016–2019 and broke in
   2020–2023.
2. **The holdout gains are suggestive, not evidence:**
   - 4 sets × 3 horizons × 3 comparisons is 36 tests, so a few p < 0.05 are expected by chance.
   - The two strongest results come from the post-hoc set C and from an ensemble.
   - The holdout has only 8–10 origins.
3. **Data coverage limits the permit covariates.** Before 2022, Census monthly county files list only about 800
   counties (about 3,000 since 2022), so a metro's monthly total exists for about 90 metros. Sets A and B are
   therefore scored on a subset of mostly single-county metros. Set R covers every metro and reaches the same
   conclusion.
4. **What would change the conclusion:** a prospective record. If the ensemble keeps beating momentum on forecasts
   issued from now on (`/forecasts/prospective` would track it if it were published as a shadow model), the
   evidence would no longer depend on a re-used holdout.

## Why not more complex models

- Gradient boosting and neural networks were not tried. With 16–36 test origins, the uncertainty is dominated by
  time variation, not by functional form. A flexible model would add variance where the linear covariates already
  overfit.
- They would also add a dependency that the project's $0 and lockfile constraints do not justify.

## Limitations

- FHFA history is today's revision, so all targets are revised values (`revised_vintage_values`). QCEW values are
  revised as well.
- The expansion register was compiled in 2026. Its coverage of announcements known at D is not point-in-time:
  smaller announcements made at the time may be missing.
- PEP vintages up to 2015 were re-posted in 2016, so population covariates start in 2016.
- BPS monthly first availability is estimated (month end + 60 days) for 199 of 321 months, whose files were
  re-posted later.
