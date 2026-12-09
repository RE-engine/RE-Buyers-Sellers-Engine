# Institutional upgrade (2026-12-09, branch `alex/institutional-upgrade`)

Built on `main` at `cdc30d3` (PRs #7, #8, #9 merged). Same snapshot `snap-588c3d291113130f`; no data re-ingested.

- **Evidence classes.** Every metric is classified as directly observed, indirect proxy, derived statistic,
  model-based estimate, predictive forecast or scenario projection (`configs/metrics.yaml` → `evidence`), with
  `proxy_for` and `not_a_measure_of`. Served by `/api/v1/metrics`; shown as badges across the UI. Misleading names
  corrected: gross vacancy, residential mobility, housing stock growth, financed-only HMDA purchases.
  See [methodology](methodology.md#evidence-classes).
- **Homepage** reorganised into ten numbered sections: overview, primary indicators, geography and history, buyers,
  sellers, liquidity, affordability, employment and risk, signals and models, coverage and methodology. The United
  States is the default market. KPI tiles show the current value, the comparable previous value, the absolute and
  relative change, period, sparkline (four or more real points only), source, evidence class and release date.
- **Data dates.** `/health` returns `snapshot_built_at`, `latest_release_available`, `latest_retrieved_at` and the
  release count. The context bar shows the build and latest-release dates; the snapshot id moved to a Provenance
  disclosure. The point-in-time cutoff is labelled as such.
- **Navigation** follows Market Intelligence / Property & Geographic / Research & Models / Governance & Data, and
  links only to working routes (anchors added on the data and forecast pages).
- **Historical charts** gain 1Y/3Y/5Y/10Y/Max ranges, index-to-100 normalisation and a CSV of the range shown.
  `/series` accepts `period_from` (applied after the vintage rule, so releases are never spliced).
- **Numbers.** No `-0.0` or `+0.0` anywhere; values keep full precision. Missing values say why: not published at
  this geography level, suppressed, or no observation.
- **Fixes.** The 30-year mortgage-rate trend asked for a `weekly` category that does not exist and never loaded.
  The homepage state table no longer ranks FHFA index levels, which are not comparable across states.
- **Watchlist** flags significant changes above a user threshold and new releases since a market was added;
  exports CSV. No notifications are sent.

# Release notes: V1 release candidate (2026-12-08)

**Branch:** `alex/release-v1` ([PR #7](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/7) into
`main`; not merged, needs owner approval). It is the consolidated candidate: `7221c35` fast-forwarded with the
follow-up work (`alex/v1-followup`, [PR #8](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/8)) and the
interface redesign (`alex/ui-institutional`). No commit was rewritten and nothing was force-pushed.

**Data:** snapshot `snap-588c3d291113130f` (transform version 14, 10.4M observations), reused, not re-ingested.

**Status:** an internal research MVP on free public data. No owner decision is approved. Forecasts, indices and
segments are experimental; corporate expansion is research-only.

## New since `7221c35`

- **Interface.**
  - A monochrome institutional design: white surfaces, black type, grayscale only, serif page titles, ruled
    sections instead of cards.
  - Chart series differ by shade, dash and marker; maps use a gray ramp with white for unavailable areas.
  - A sticky top navigation bar with category dropdowns replaces the left sidebar. It is usable from the
    keyboard and collapses to an accordion on tablets and phones.
- **Fixes.**
  - Coverage headline counts read the oldest release (838 counties); they now use the newest release of the
    widest product (3,217).
  - Comparison links in the API's repeated form (`?geo=a&geo=b&geo=c`) dropped all but one market. They now
    compare every market and are rewritten to `?geos=`, with a regression test.
  - Overview rows no longer show duplicate-looking ACS signals, and national gaps read "County/metro only".
- **Approval-ready data paths, all `approved: false`.**
  - National HMDA 2018–2023 (decision 8).
  - BLS LAUS flat files with an owner-supplied contact (decision 7).
  - NCES EDGE and CCD school-district files (P2 D1).
  - Each is pinned and dry-run tested outside the snapshot.
- **Coverage diagnostics.** Every missing county is classified per source, separating publisher eligibility and
  boundary vintages from real gaps.
- **Docs.**
  - [Known limitations](known-limitations.md).
  - The PRD-to-API [endpoint mapping](api-quickstart.md#prd-endpoints-and-where-they-are-implemented).
  - [Follow-up measurements](progress.md#v1-follow-up-2026-12-08-alexv1-followup).

## Validation

`bash scripts/validate.sh --audit` and `bash scripts/benchmark.sh` on `4bf414c`, against snapshot
`snap-588c3d291113130f` (Apple M2, Python 3.12.16, Node 22.22.2):

| Check | Result |
|---|---|
| Lint, lockfile, typecheck, production build | pass |
| Backend tests | 421 passed |
| Frontend unit tests | 61 passed |
| Real-data route sweep | 456 requests, 0 server errors (315 × 200, 125 × 404 no data, 13 × 403 research gate, 3 × 422 invalid input) |
| Browser journeys, including axe accessibility | 92 passed, 1 skipped (the performance file, run separately) |
| Python and npm dependency audits | 0 known vulnerabilities |
| API latency, 32 routes | every p95 under 1 s; slowest is the gated event study at 706 ms; peak RSS 286 MB |
| Page loads, cold / warm | profile 353 / 209 ms; three-metro comparison 431 / 316 ms; forecasts 188 / 139 ms; county map 960 / 931 ms (targets 2 s, 3 s for the map) |

Gates were checked by direct requests to the served app with `RE_RESEARCH_PREVIEW` unset. Corporate expansion and
the school premium study answer 403. NCES, BLS flat files and HMDA 2018–2023 stay `approved: false`; only the
approved national HMDA 2024 is offered. The launch check served the app from the `alex/release-v1` worktree on
127.0.0.1:8000, with the snapshot ready.

## Outstanding before `main`

Owner decisions: items 7 (BLS), 8 (HMDA years), 9 (FHFA availability date), P1 D1–D5 (corporate expansion, 0 of
87 events analyst-confirmed) and P2 D1–D3 (school districts). Also: a clean-clone install on a second machine, a
cofounder walkthrough, and approval to merge PR #7.

---

# Previous: internal MVP, release candidate v3 (2026-12-06)

**Branch:** `alex/integration-2026-12-06-v3`. Local only; not pushed or merged.

**Composition:**
- `alex/development` at `9fded20`, merged with `alex/backend-intelligence` at `4e598f0`;
- the release documentation;
- `alex/development` re-merged at `cd0f370` (Antigravity's accessibility fixes, `80b2f4b`).

**Data:** snapshot `snap-5fee0f4b1d90352f`, transform version 5, forecast version 6.

**Status:** an internal research MVP on free public data. No owner decision is approved
([matrix](owner-decision-matrix.md)). Forecasts, indices and segments are experimental.

## What is in it

- **Data.**
  - Census ACS (1- and 5-year) and PEP; IRS SOI migration; FHFA HPI (including derived indexes for divided metros
    and county annual indexes); HMDA 2024 nationwide.
  - BLS LAUS (states plus a keyless sample) and QCEW; Census building permits; Freddie Mac PMMS; OMB 2023 metros
    and Census boundaries.
  - About 6.5 million observations, each with its MOE, flags, missing reason, lineage and availability basis.
- **Exploration.** Profiles, comparison with overlap-aware significance tests, map, rankings, historical as-of
  replay, screening with CSV export, distribution and relationship analytics, data quality and freshness, reports.
- **Analysis.** Experimental property-value forecasts under 12 months (at most 6.9 months on this snapshot), with
  walk-forward evaluation and an immutable ledger. Also:
  - seven experimental descriptive indices;
  - segments and peers;
  - price-decline history;
  - rent-against-buy, seller-proceeds and mortgage arithmetic on user-stated assumptions only.
- **Research modules behind gates.** Corporate expansion answers 403 without `RE_RESEARCH_PREVIEW=1`. School
  districts are ACS resident profiles only; the premium study stays disabled.

## New in this candidate

- **Median gross rent and median real estate taxes** (ACS B25064, B25103), 2021–2025.
  - Census cap codes are verified against every held file, and their rows are flagged. Any future
    open-interval code the engine does not know is flagged `unrecognized_censoring_code`.
- **Fix.** Distribution and relationship statistics no longer treat capped medians ("$250,000+", "$3,500+") as
  exact values. They are left out and counted (`excluded_censored`).
- **Fix.** Backups were refused forever once any refresh had run, because the check tested whether the lock file
  existed. It now tests the lock itself.
- **Frontend (Antigravity).**
  - The 13 browser failures of candidate v2 are fixed (Watch button label, 320 px reflow).
  - Screen, analytics, quality, risk, calculator and availability-metadata views are wired to the v5 API.
  - Accessibility and reflow tests now cover the screener, workspace, reports and historical replay.
- **Docs.** [Owner decision matrix](owner-decision-matrix.md);
  [acquisition plans](research/acquisition-plans.md) for the seven remaining data gaps.

## Validation (`validate.sh --audit` on this candidate, isolated v5 data build)

| Check | Result |
|---|---|
| Lockfile, Python environment | Pass |
| Backend tests | 308 passed |
| Typecheck; frontend unit tests; production build | Pass; 47 passed; pass |
| Real-data route sweep (no 5xx, no look-ahead, horizons under 12 months, every metric catalogued) | No failures |
| Browser journeys, accessibility (axe, WCAG 2.1 A/AA) and 320 px reflow | 68 passed, 0 failed, 1 skipped (the performance test, run by the benchmark instead) |
| `pip-audit`, `npm audit` | No known vulnerabilities |
| Benchmarks | All standard API queries under 0.75 s; map 0.89 s warm (target 3 s); pages 0.10–0.25 s warm; peak RSS 224 MB |
| Rebuild reproducibility | The isolated build matches the working build: 6,476,627 rows, identical content hash |
| Backup | Create, restore and verify on the real record: 2,033 files, no problems |
| Data quality | 426 series: 374 ok, 28 unreliable, 17 incomplete, 7 undated, 7 unavailable (by design) |

`validate.sh --audit` ends "all checks passed".

**Resolved during integration.** The first run of this candidate, at `797516b`, had 3 accessibility failures. They
were fixed by Antigravity in `80b2f4b`:

| Page | axe rule | Element |
|---|---|---|
| `/data/` | `scrollable-region-focusable` (serious) | A `max-h-80 overflow-auto` region without keyboard focus |
| `/screener/` | `select-name` (critical) | A select without an accessible name |
| `/history/` | `label` (critical) | The date input with value `2026-04-01` has no label |

No test was weakened or skipped to reach these results.
