# Statistical analytics (`/api/v1/analytics/*`)

**Status:** implemented 2026-12-06 (third pass), descriptive only. **Code:** `backend/app/analytics/distributions.py`
(pure statistics) and `backend/app/api/analytics.py` (routes). **Tests:** `backend/tests/test_analytics_stats.py`.

Values come from the same resolution as `/screen` and `/rankings`: one release and period per metric, one geography
vintage, one ACS product, availability by `as_of`. Parameters `geo_type`, `state`, `acs_product`, `reliability` and
`as_of` behave as in [screening](screening.md).

| Route | Returns |
|---|---|
| `GET /analytics/distribution?metric=` | `n`, mean, SD, min, max, percentiles p1–p99, IQR, adjusted skewness, a histogram (`bins` 5–50), and robust outliers: modified z-score (0.6745 · deviation from the median / MAD) above 3.5, Iglewicz and Hoaglin's cut-off |
| `GET /analytics/relationship?x=&y=` | Pearson r with a 95% Fisher-z interval, R², Spearman ρ (average ranks for ties), over geographies having both values, and the scatter points (`points=false` to omit) |

Already served elsewhere: forecast errors (`/forecasts/evaluations`, `/forecasts/prospective`), coverage (`/coverage`)
and missing data by reason (`/data/quality`, and `excluded` counts in `/screen`).

## Rules

- **Minimum sample.** Fewer than 30 geographies (after reliability exclusion): `statistics` or `association` is `null`
  with `withheld` explaining why. Nothing is computed on a handful of areas.
- **Reliability.** Values graded unreliable (CV over 30%) are left out by default and counted (`excluded_unreliable`).
- **Capped medians.** A top- or bottom-coded median (flags `top_coded`, `bottom_coded`, `unrecognized_censoring_code`;
  for example rent "$3,500+" stored as 3,501) is a cap code, not a value. It is always left out of the statistics,
  whatever `reliability` says, and counted (`excluded_censored`; per axis on `/relationship`). `/screen` keeps these
  rows, with their flags, because a cap still sorts and filters correctly.
- **Period mismatch is stated.** When x and y describe different periods (a 5-year ACS window against a PEP year),
  `period_mismatch` says so.
- **No causal or individual reading.** An association between area values does not show cause and does not describe
  households (ecological fallacy). Screening many pairs finds chance correlations; the notes say so.
- **Outliers are not errors.** They are listed for inspection with their modified z-score.
