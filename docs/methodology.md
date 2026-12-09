# Methodology

These rules hold across the API, the UI and exports. Definitions live in `configs/metrics.yaml`; all are *proposed* until approved under decision 0001.

## Evidence classes

Every metric has one evidence class, set in `configs/metrics.yaml` under `evidence` (per-metric overrides, then a default per source; platform-computed metrics default to *derived*). `/api/v1/metrics` returns it with `proxy_for` and `not_a_measure_of`, and the UI shows it as a badge on KPI tiles, metric rows and metric cards.

| Class | Meaning | Examples |
|---|---|---|
| Directly observed | Counted or surveyed by the publisher for this concept; survey estimates carry a 90% MOE | ACS median household income, BPS permits, IRS SOI flows, PMMS rates, recorded sales |
| Indirect proxy | Measures a related quantity used as a signal | Gross vacancy (housing slack, not liquidity), residential mobility (turnover, not seller activity), HMDA purchase originations (financed purchases, not all transactions), HMDA median loan amount (not sale price), household growth (not purchase demand) |
| Derived statistic | Computed here from published inputs with a documented formula | Price-to-income, cost-burden shares, homeownership rate, housing stock growth |
| Model-based estimate | The publisher's model, index method or weighted sample | PEP population, BLS LAUS substate rates, FHFA HPI, NMDB, FEMA NRI, LODES |
| Predictive forecast | Experimental out-of-sample prediction, walk-forward evaluated | `/forecasts` outputs |
| Scenario projection | Deterministic result of user-chosen assumptions | `/scenarios` outputs |

The ACS median home value is the owner's own estimate pooled over the survey period, not a recorded sale price; housing stock growth is not listing inventory; homeownership rate is not buyer demand. A change "significant at 90%" passes an ACS sampling-error test; it is not a forecast confidence.

## Display rules

- A value that rounds to zero at display precision is shown unsigned (`0.0 pp`, never `-0.0 pp` or `+0.0 pp`); stored values keep full precision.
- KPI changes compare like with like: year over year for weekly, monthly and quarterly series (so not-seasonally-adjusted data are not compared across seasons); for ACS 5-year only a non-overlapping window five or more years earlier; otherwise the preceding annual value, naming any multi-year gap. Rates change in percentage points, never as a relative percent.
- Sparklines need at least four real observations in the last ten years; nothing is interpolated.

## Values and missingness

- **A missing value is null with a `missing_reason`, never zero.** The reasons are:
  - `not_published`: absent from the source;
  - `suppressed_by_source`;
  - `unaggregatable`: cannot be derived for this geography;
  - `incomplete_members`;
  - `not_computable`;
  - `zero_denominator`.
- **Absent and published-null are different.** A geography that is absent from a release (for example, ACS 1-year below 65,000 people) is not published. A published null keeps its reason. The UI shows both as "Unavailable", and the reason appears on hover or in the table.
- **Every value carries its provenance:** source, release, product, geography vintage, period, publication date, the date it became available, quality flags and the snapshot id.

## Uncertainty and reliability

- **Margins of error.** ACS estimates carry published 90% margins of error. Derived ratios and shares use Census approximation formulas; those built from summed components are flagged `moe_approximate`, and a ratio that falls back to the ratio formula is flagged `moe_ratio_fallback`. From transform version 5 derived values are graded like survey estimates (a `cv:` flag), so a grade is as approximate as the margin it comes from; without a margin there is no grade.
- **Reliability grades (proposed policy).** The grade uses CV = MOE / 1.645 / |estimate|:
  - CV ≤ 15%: reliable;
  - 15–30%: use with caution;
  - over 30%: unreliable.
- **Rankings** exclude unreliable estimates by default.
- **Differences** (comparisons and change signals) use the Census test at 90% confidence. When either value has no margin of error, the test is reported as not possible rather than as a pass.

## Comparability

- **Comparisons** use one release and one period for every geography. When no single release covers them all, the API says so instead of mixing releases.
- **Time series** are split into segments that share one product and one geography vintage:
  - ACS 1-year and ACS 5-year are never joined.
  - A metro re-delineated in 2023 starts a new segment.
  - For releases that revise history (PEP vintages, FHFA), only the latest release is drawn. Splicing PEP's 2010-based and 2020-based estimates is an open owner decision.
- **Metros FHFA publishes only as divisions.** For the 13 metros the 2023 delineation splits into metropolitan divisions (Atlanta, Boston, Chicago, Dallas, Detroit, Los Angeles, Miami, New York, Philadelphia, San Francisco, Seattle, Tampa and Washington; listed in `build.json` under `transforms.fhfa.division_parents`), FHFA publishes one index per division and none for the metro. The metro index is derived (`observation_type = derived`, flagged `derived_from_metropolitan_divisions`): each quarter's log change is the mean of its divisions' log changes, weighted by fixed shares of owner-occupied units from the earliest ACS 5-year release covering every member county (2015–2019). With fixed weights the chain is the weighted geometric mean of the division indexes, so it sits on FHFA's own base period and is comparable with published metros. It is never built from a partial set of divisions: the purchase-only index is not derived for Boston, Chicago and San Francisco, where a division lacks it. The 2015–2019 weights carry information later than the early quarters they weight, a look-ahead in the weights only, of the same kind as FHFA's revised history.
- **Overlapping ACS 5-year windows** share sample years. Change is tested only between non-overlapping windows.
- **Dollar values** are nominal unless a flag says otherwise.

## Point in time

- **As-of cutoff.** `as_of` (the UI's "Data available as of") keeps only releases whose `available_from` is on or before the date. Releases with no known date are excluded, and every as-of response names them (`excluded_undated_releases`). The availability rules are in decision 0002.
- **Availability basis.** Each row says what its `available_from` rests on (`availability_basis`): a documented publication date (catalog `published_at` with its evidence page), the file's Last-Modified date when no publication date is documented, a later Last-Modified date when the file was re-posted after publication (`republished_file`; the later date governs), a per-row release date (PMMS), an update date stated inside the file (FHFA county, `source_stated_date`), the retrieval date as an upper bound (BLS LAUS, whose API sends no date: `retrieval_date`) or nothing (`unknown`). A release built from several files takes its weakest file's basis. No date is estimated.
- **Product precedence.** When one query can see two products of a metric with the same period and availability (ACS 1- and 5-year), the 5-year estimate is used (`store.PRODUCT_PRECEDENCE`). An explicit `product` always wins.
- **Revision look-ahead.** FHFA history is the latest revision. Backtests on it are flagged `revised_vintage_values` because they flatter accuracy. Historical views never show it: signals, peers and the expansion event study use the strict `available_from` cutoff, not first-publication dates (`first_available_from`), which would show today's revision of an old quarter as if known then.

## Supply, employment and mortgage rates

- **Building permits (Census BPS).** Units authorized, from the annual county estimates (which include Census
  imputation for non-reporting offices). Permits are authorizations, not starts or completions. Counties with no
  permit-issuing office are absent, not zero. A metro value is the sum of its 2023 member counties, only when every
  member is present.
- **Covered employment (BLS QCEW).** Annual average jobs covered by unemployment insurance, by place of work. They
  are never mixed with LAUS (residents) or ACS. Metros are summed from complete, disclosed member counties.
- **Mortgage rates (Freddie Mac PMMS).** A weekly national average contract rate, stored unaltered and attributed.
  Each weekly figure is published on its own date and never revised, so a row is available from its week date
  (flag `available_from_release_week`). This is the one source whose rows carry a per-row availability earlier than
  the file's Last-Modified date; the exception rests on the absence of revisions.

## Market indices

Experimental, equal-weighted means of percentile ranks of named components, under the same release, period and
as-of rules as rankings. The details are in [specs/market-indices.md](specs/market-indices.md). They describe
relative position. The [validation](research/index-validation.md) found no short-run predictive skill beyond price
momentum.

## Migration universes

IRS SOI counts people on matched tax returns, PEP counts residents, and ACS counts people who moved in the past year. They are reported side by side and never summed or used as one another's denominators.

## Forecasts

Walk-forward evaluation against naive baselines, residual-based intervals, and the status rules are described in [research/model-evaluation.md](research/model-evaluation.md).

**Horizon policy (forecast version 6).** A published forecast must end less than 12 months after both clocks:

- the origin period: target period minus origin period, under 11.5 months;
- the date its data became available (`months_ahead`).

`forecasting.run` asserts both, and `scripts/sweep.py` checks every target served.

- **Published targets:**

  | Target | Data | Horizons |
  |---|---|---|
  | Purchase-only index | Quarterly | 1–3 quarters |
  | All-transactions index | Quarterly | 1–3 quarters |
  | National purchase-only index | Monthly | 1, 3, 6 and 9 months |

  The monthly 1-month horizon is a nowcast: its target month has ended before FHFA publishes it (`months_ahead` about
  −1).
- **Population is research-only.** The earlier population target (1–5 years ahead) broke the policy. Even its
  1-year horizon ends 12 months after the origin year, although only about 3 months after the vintage's release. It
  is evaluated on request (`--target population_growth`, written to `research_*` files) and never published. The
  coverage figures below are kept as research results.
- **Covariates:** tested and not adopted. See [research/forecast-covariates.md](research/forecast-covariates.md).

**Interval calibration (forecast version 2).**
- Three interval methods are computed for every model:
  - the empirical quantiles of past scaled residuals;
  - adaptive conformal intervals (Gibbs and Candès, 2021) with γ = 0.05;
  - the same with γ = 0.25.
- **Adaptive update.** The adaptive method moves each origin's miscoverage level by the misses of earlier origins, using only origins whose truths were observable by then.
- **Choice of method.** For each target and horizon the engine keeps the method with the lowest mean Winkler interval score for the selected model, measured on the selection window only (from forecast version 5, only cases whose truth period ends before the test window). The Winkler score is a proper scoring rule: it adds the interval width to 2/α times each miss. Ties keep the empirical method, and the test window is never used.
- **Outcome on `snap-2708c92ed9b76105`.**
  - Adaptive intervals won only for property-value change at one quarter ahead. Test coverage there rose from 0.78 to 0.80, and the mean width from 0.039 to 0.043.
  - Everywhere else the empirical method scored better.
  - Population growth under-covered in the test window, at 0.57–0.67 against a nominal 0.80 for one to two years ahead. Forecast version 3 traced this to cases spanning the 2020 estimates-base change. Origin 2020 at one year covered 0.30, while clean origins on both sides covered 0.74–0.82. Those cases are now a reported slice that does not calibrate or decide status (see [model evaluation](research/model-evaluation.md)). The rule was fixed from the vintages' documented bases, not tuned on test outcomes.
- **Significance.** A model replaces the naive forecast only if a one-sided Diebold–Mariano test across forecast origins finds its gain significant (p < 0.05). Otherwise the status is `skill_not_significant` and naive is published.

- Property-value change horizons are 1–3 quarters, always under 12 months.
- Every forecast is experimental until an owner approves its target.

## Out of scope by design

- No individual records, seller propensity, protected-class fields, lending eligibility or appraisal.
- HMDA race, ethnicity and sex fields are never read.
- School district values describe residents (ACS), not school enrollment or quality.

**Real-time record (forecast ledger).**
- **Recording.** Each forecast run writes its published and baseline forecasts once to `data/metadata/forecast_ledger/`, one immutable file per snapshot, forecast version and target. A rerun never rewrites an existing file.
- **Scoring.** Later runs score entries issued by earlier snapshots whose truth has since been observed. They use the backtests' own truth definitions and count only the first issue of each forecast.
- **Output.** The scores are interval coverage, MAE in log change, and skill against the naive forecast issued alongside. Once three origins have matured, a Diebold–Mariano p-value is added. The output also shows what is pending: the count, and the earliest target period.
- **Integrity.** `index.jsonl` records each file's sha256 when it is written (append only). A file that changed, disappeared or was never indexed is reported (`integrity_problems` in the API and `ledger_integrity_problems` in `forecast_run.json`) and is not scored. Files written before the index existed were adopted at first sight.
- **Status.** This is the real-time evaluation that revised FHFA history cannot provide. The ledger started with `snap-2708c92ed9b76105` on 2026-12-05, so nothing has matured yet. Ledger results never feed model fitting or selection.

