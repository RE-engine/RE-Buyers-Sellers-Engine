# Progress, benchmarks and audit

**Status on 2026-12-08.** The consolidated release candidate v1 is on `alex/release-v1` (PR #7, not merged); it includes the follow-up work and the interface redesign (sections below). `alex/development` was merged into `main` through [PR #3](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/3) on 2026-12-07, followed by [PR #4](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/4) (data coverage and explanations for unavailable analytics) and [PR #5](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/5) (CSV export of comparisons, clean-install fixes); see [Merged to main](#merged-to-main-2026-12-07) below. CI passes on `main`. The figures in the sections that follow are dated and were measured on `alex/development` before the merge.

Previously updated 2026-12-06 on `alex/development` after an independent audit of the core engine, the merge of Antigravity's final audit (`alex/agy-final-audit`, merge `0505f36`), the resolution of the five core defects its review reported, and a final corrective pass on Antigravity's release audit (below). The technical handover is [handover.md](handover.md). All owner gates in decision 0001 and proposals P1–P6 are still open; they are summarized in [owner-decisions.md](owner-decisions.md).

## Consolidated release candidate (2026-12-08, `alex/release-v1` at `4bf414c` + docs)

`alex/release-v1` was fast-forwarded through `alex/v1-followup` (PR #8, whose commits are now all in PR #7) and
`alex/ui-institutional`, the monochrome design and top navigation. History was linear, so nothing was rewritten.
One defect was fixed: comparison links in the repeated `geo` form dropped markets. A regression test covers it.

PRD review: the definition of done (section 27) and the P0 interface requirements are met. Three differences are
recorded in [known limitations](known-limitations.md#scope-against-the-prd): the API path naming, no Parquet
report export, and no separate Settings page. Measurements are in the [release notes](release-notes.md#validation).

## V1 follow-up (2026-12-08, `alex/v1-followup`)

Work on top of release candidate `7221c35`, which is unchanged. Nothing new is ingested into the snapshot, and no source is activated: every new release is `approved: false`.

**Nationwide HMDA 2018–2023 (owner item 8).** The national LAR files are pinned in `configs/catalog.yaml`: 2019–2023 one-year, and the 2018 three-year file, because FFIEC's 2018 one-year URL answers 404. The existing pipeline streams each CSV once, keeps 11 projected columns in a cached Parquet extract keyed by sha256, and aggregates in DuckDB (1 GB memory limit, 2 threads). macOS `__MACOSX/` resource forks are ignored. Growth from 2018 to 2019 is flagged `endpoints_from_different_files`.

Dry run on 2023, outside the snapshot:

- 11.56M records, 3.02M eligible loans.
- 62 s to extract, 0.9 s to aggregate, 478 MB peak RSS.
- 3,224 counties, 54 states and territories, 387 metros.
- Seven sample counties and the Austin metro (33,269) equal the existing county extracts exactly. The nation equals the sum of states plus 856 loans with no state.
- Metros with an absent member county are dropped, not understated: Connecticut (legacy county codes in the file), Kahului (Kalawao has no records) and Worcester (a Connecticut member).

**BLS LAUS flat files (owner item 7).** `download.bls.gov/pub/time.series/la/` serves every county (`la.data.64.County`) and metro (`la.data.60.Metro`) series with no quota. It answers 403 without a contact User-Agent. The catalog entry `bls_laus.bulk` is `approved: false`. When it is approved, the downloader requires `BLS_CONTACT` from the environment, sends it only as the User-Agent, and never stores it. Validation checks the header, the LAUS series ids and the area type. The transform streams the file, and a series held by both an API response and a flat file is taken once, from the newest retrieval. No contact is configured, so nothing is fetched.

**Coverage gaps (diagnostics).** Each missing county is now classified per source in `/api/v1/coverage/diagnostics` (`county_gaps`) and in the coverage center. The non-current codes are Puerto Rico, territories, non-standard codes and retired codes. For the 3,144 current counties (50 states and D.C.) the classes are published without a value, a newer code absent from the source, and absent from the source.

| Source | Current counties with a value | Cause of the gap |
|---|---|---|
| ACS, PEP, FEMA NRI, FHFA loan limits | 100% | None |
| QCEW, IRS | 99.97% | Kalawao, HI (about 80 residents) is absent from both files |
| HMDA | 99.9% | 15005, 46017, 48269 have no records |
| LODES | 99.7% | Connecticut planning regions (boundary vintage) |
| Building permits | 97.3% | 82 counties are absent from the BPS county files (publisher coverage) |
| FHFA county HPI | 88.9% | 346 counties are absent from FHFA's file (publisher eligibility) |
| FHFA UAD | 97.7% | 60 suppressed by the publisher |
| CFPB MPT | 16.2% | Publisher rule: at least 1,000 sampled mortgages |
| LAUS | 0.2% | Ingestion scope: states and samples until item 7 is decided |

None of these is a pipeline defect. The ACS 1-year 65,000-population threshold is a product rule; the coverage center now reports ACS 5-year coverage.

**NCES school districts (P2 D1).** The approval-ready releases are pinned:

- EDGE GRF 2024 and 2025 county relationship files (GRF24 with sha256).
- CCD 2023–24 LEA directory (029).
- CCD 2023–24 LEA membership (052).

The membership parser now streams the 648 MB CSV member instead of loading it. An approved directory release sets each district's unified, elementary or secondary type from its grade span in the build.

Dry runs on the real files, outside the snapshot:

- GRF24: 27,655 links in 0.6 s with 190 MB peak, 13,362 districts in 3,235 counties, every district's land shares summing to 1.
- CCD directory: 19,637 districts in 0.4 s (13,717 unified, 4,373 elementary, 1,547 secondary).
- CCD membership: 18,546 districts and 49.7M students in 15.6 s with 154 MB peak. 39 districts are suppressed by NCES, and all of them are in the directory. Austin ISD has 72,830 students.

The GRF24 and both CCD archives are pinned by sha256. NCES serves files slowly (about 12 minutes for 60 MB).

**Frontend review.** The 10 key pages were screenshotted at 1440×900 and 390×844, with no horizontal overflow. The console errors were expected 403 (research gate) and 404 (no series) responses, which the pages handle. Fixes:

- The coverage center's headline counts read the oldest release; they now use the newest release of the widest product (counties: 3,217 of 3,287 known, ACS 5-year 2024).
- The overview's ACS signal rows are labeled 1-year or 5-year (they looked like duplicates).
- Sources not published nationally show "County/metro only" with an explanation.

**Remaining blockers (owner).**

- Item 8: approve each HMDA year.
- Item 7: either a BLS key or an approved `BLS_CONTACT` for flat files.
- P2 D1: NCES sources.
- FHFA county HPI and BPS gaps can only be closed by the publishers.

## Release candidate v1 (2026-12-08, `alex/release-v1`)

Engineering candidate only: no owner decision is recorded and nothing is merged into `main`. Data: `snap-588c3d291113130f`
(transform version 14, 10.4M observations), reused, not re-ingested.

**Integration.** `main` (`c78ea76`, PRs #3–#6) + `alex/integration-v13` (`65078c0`, Antigravity's V13 backend and V12
release) + `alex/nationwide-backend` (`e6d0a00`, v14 feature schema, CT parcel fix, Sarpy County NE) + Antigravity's
uncommitted v13 worktree (research suite, expansion/school/opportunity research libraries, frontend refinements). The
uncommitted work and an earlier half-finished merge were preserved first as `backup/agy-v13-wip-20261208` and
`backup/claude-release-final-merge-wip-20261208`; no worktree or branch was reset. Redundant and not merged:
`origin/claude/sharp-johnson-2b2m5k` (same tree as `main`) and `alex/integration-nationwide-2026-12-07` (its parents are
in v13). Eleven conflicts were resolved by meaning: `main`'s shared CSV helper with v13's `availability_basis` column,
`main`'s ruff style, v13's research targets and prefixed outputs, v13's overview and forecast pages with `main`'s
per-release HMDA table and clean-install empty states. Antigravity's research libraries are not wired to any route;
`scripts/run_master_research.py` reproduces `docs/research/v13-backtest-matrix.json` byte for byte.

**Changes in this pass.**

- Fixes: WCAG AA contrast of the compare CSV button under the v13 theme; the e2e journey no longer fixes the parcel
  jurisdiction count (v14 has 14); the research script's hard-coded local path; 76 lint findings in merged code
  (closures now bind loop variables explicitly; no behaviour change).
- `/coverage/diagnostics` and a coverage-page panel: per source, geography type and boundary vintage, expected and
  actual geographies, newest-period share, periods, missing values by reason, publisher suppressions, CV grades,
  publication dates, usage terms, and registered sources absent from the snapshot.
- Indices: concurrent first requests share one table build (two parallel cold requests 2.45 s and 2.41 s, now 1.10 s
  each), and the served process builds the metro and county tables at start (first request 21–38 ms, was 1.1–1.4 s).
- Corporate expansion: the register's tiers are automated source checks, but the UI said "Primary verified". Events
  now carry `analyst_review` (pending), the summary counts analyst-confirmed events (0 of 87), and
  `scripts/expansion_review_queue.py` writes the analyst queue (75 event-study-eligible events first). The repeated
  organization-county pairs (TSMC Fab 1/2, FUJIFILM phase 2, SK Siltron opening and closure, Ericsson, Mercedes-Benz)
  are distinct phases. The event study gains an overlapping-window calendar HAC standard error (Bartlett weights
  equal to the share of shared increments); the primary specification is unchanged.

**Validation** (`bash scripts/validate.sh --audit`, Apple M2, Node 22.22.2, Python 3.12.16): all checks passed. Lint
clean; 414 backend tests passed, 0 failed, 0 skipped; branch coverage 92% (backend and pipelines, `pytest-cov` run
ad hoc); 61 frontend unit tests; typecheck; production build; real-data sweep 456 requests (315×200, 13×403 gated,
125×404 no data, 3×422 invalid input), 0 failures; 91 browser tests passed, 1 skipped by design (`perf.spec.ts` runs
under `benchmark.sh`); `pip-audit` and `npm audit`: no known vulnerabilities. A further probe of 17 geographies (New
York, Chicago, Casper WY, Fairbanks AK, Loving County TX, Kalawao HI, Bethel AK, San Juan PR, CT planning region 09110
and legacy county 09001, Oglala Lakota SD 46102 and retired 46113, Miami-Dade, Vermont, DC, an invalid id and an
invalid type) across 9 routes plus compare, reports, export, search, map and as-of returned no 5xx.

**Forecasts and segments** rerun with the integrated code reproduce the snapshot's results exactly (only timestamps and
run times differ); forecast version 6, no ledger integrity problems. Property-value targets keep status
`passes_retrospective_backtest_pending_approval`; nothing is approved.

**Event study** (research gate on, same snapshot): 386 metros, 56 events, +0.64%, placebo p = 0.075, calendar-cluster
p = 0.090, HAC p = 0.207, pre-trend p = 0.031 (failed), MDE 1.01%, out-of-sample MAE 15% worse than the matched-control
baseline (`no_out_of_sample_gain`). The earlier report (57 events, p = 0.087) used an earlier snapshot.

**Benchmarks** (`bash scripts/benchmark.sh`, Apple M2): every API route p95 under 1 s (slowest: research-only event
study 747 ms, data quality 581 ms, HTML report 203 ms; coverage diagnostics 19 ms warm, 0.90 s once per snapshot);
pages warm/cold: profile 234/437 ms, comparison 277/365 ms, forecasts 105/319 ms, map of 3,222 counties 985/1,072 ms
(target 3 s); peak RSS 312 MB (target 4 GB).

**Security.** With the research flag unset, every corporate expansion route answers 403 and school premium analysis 403;
the operator refresh answers 404 unless `RE_ADMIN_TOKEN` is set (Bearer, constant-time compare); a foreign Host header
gets 400; the API binds 127.0.0.1. Only Playwright and the benchmark set `RE_RESEARCH_PREVIEW=1`. CSV cells are
formula-neutralized, including the new exports. No key is set in the shell and none is committed.

**Measured nationwide coverage** (`/coverage/diagnostics`; counties against the 3,287-entry census list incl. Puerto
Rico): ACS 98.3%, QCEW 98.4%, FHFA loan limits 98.3%, FEMA NRI 98.3%, HMDA 98.1% (2024 only), PEP 96.0%, IRS SOI
95.9%, LODES 95.6%, building permits 93.7%, FHFA HPI annual 85.0%, CFPB mortgage performance 15.5%, property records
7.7% (254 counties), BLS LAUS 0.2% (7 counties; 52 states). Metros (393, OMB 2023): ACS, QCEW, HMDA, FHFA HPI, PEP and
IRS 98–100%; LAUS 2.

**Not done in this pass (P1/P2).** Nationwide HMDA 2018–2023 (each year is 7 sample counties; the 2024 path is the
template, but the multi-GB yearly LAR files were not downloaded during release work); nationwide LAUS (needs the free
`BLS_API_KEY`, an owner registration; batching, quota limits and quarantine of truncated answers already exist); NCES
ingestion (catalog entry stays gated); new expansion events; human stakeholder acceptance.

## Status by plan task

| Task | State | Done | Remaining |
|---|---|---|---|
| 1 Feasibility (M0) | ~90% | Source and coverage evidence; metric and forecast go/no-go | Owner approvals |
| 2 Ingestion and snapshots | 100% | Validated, atomic, incremental, point-in-time; POST sources with env-only keys | — |
| 3 Geography | ~98% | Versioned keys, OMB 2023 metros, code-change breaks plus the Census list of code-preserving boundary changes (`configs/geography_changes.yaml`), boundaries, approval-gated crosswalks; the profile warns about changes | No crosswalk approved |
| 4 ACS analytics | 100% | 23 ACS metrics with MOE and reliability inputs; growth and demand pressure. Top codes checked against all 2018–2025 releases. The 2025 home-value top code (3,000,001) is recognized, and unknown codes are caught | — |
| 5 HMDA and IRS | ~98% | IRS national. HMDA 2024 nationwide from the pinned One Year file: 3,223 counties, 54 state-level areas, the nation and 392 metros. Integrity checks, reconciled with the county extracts and across levels, cached extraction | P3 approval of the national scope (built as proposed); earlier years not listed |
| 6 Read API | 100% | 23 routes incl. map, series, scenarios and operator endpoints; OpenAPI; contract tests | — |
| 7 UI | ~95% | Next.js static UI served by the API: overview, profile (8 tabs incl. peers with robustness, geography-change warnings), map, compare, rankings, segments, forecasts (DM p-values, real-time record), scenarios, data. Browser tests on real data: journeys, 19 axe WCAG 2.1 A/AA scans and 12 checks of reflow at 320 px | Owner sign-off on the stack ([0003](decisions/0003-frontend-stack.md), proposal P6 in [0004](decisions/0004-blocked-work-proposals.md)); P2 saved settings |
| 8 Forecasting | ~95% | Baselines, ridge, walk-forward, empirical and adaptive conformal intervals chosen by interval score, point-in-time gating. Diebold–Mariano significance gate (`skill_not_significant`). Base-change and boundary-change cases are reported, not calibrated on. A hash-verified forecast ledger is scored as forecasts mature. Selection sees no test-period truth; coverage carries a clustered standard error. API, UI. Version 5 | Household growth blocked; population 2–5 years lacks test origins; the real-time record needs matured horizons, the first in early 2027 |
| 9 Coverage and refresh | ~92% | National ACS, PEP, IRS, FHFA (including annual county indexes for 2,795 counties) and HMDA 2024. BLS LAUS for all states plus samples. Refresh script, job and admin endpoint ([coverage](research/coverage-report.md)). BLS key runbook ([bls-api-key.md](bls-api-key.md)) and request pacing | BLS counties and metros need the owner to register a key (P4) |
| 10 P1 analytics | ~88% | Change detection, peer ranks, rankings, mortgage scenarios ([spec](specs/scenarios.md)), segments and nearest peers with robustness to ACS sampling error ([spec](specs/segmentation.md)), market reports in JSON and printable HTML ([spec](specs/reports.md)) | Indices need the owner's scoring policy (P5); no composite is built without it |
| 11 Release validation | 100% | CI on Python 3.12 and 3.14 and Node 22 and 24, `validate.sh` (with audits and the real-data route sweep), `dev.sh`, end-to-end tests, benchmarks, install and operations docs, release checklist, [demo workflow](demo.md). Clean-clone install record. Branch coverage 91%, 95% outside the intelligence modules (see below) | — |
| Corporate expansion module | ~85% | Contracts, lifecycle with milestones and revisions, dedup pipeline, event study with matched controls, contamination blocking, placebo and calendar-clustered inference, MDE, leave-future-out evaluation and strict point-in-time `as_of`, power analysis, API, dashboard, browser tests ([spec](specs/international-corporate-expansion.md)). Research gate enforced by the API. Register of 87 events, each citing a specific release (Antigravity's audit) | D1–D5 (P1). The register was compiled and checked by agents; an analyst still has to verify it before any result is used |
| School district module | ~75% | ACS district profiles, rankings, comparisons; intelligence rankings and detail with as-of; NCES EDGE/CCD parsers, comparability and enrollment tables; approval-gated catalog entry and build hook; dashboard, browser tests ([spec](specs/school-district-migration.md)) | D1 (P2): pin and ingest NCES files. D2: add B26001 and decide the flag. D3: outcomes stay out. The home-value premium study is disabled as outside the spec |

**Overall: about 93%** of the planned engineering scope, as the unweighted mean of the 13 rows (88% before the merge; the previous report rounded that to 90%). It is 0% of the required owner approvals.

M1–M3 now have a working UI over the real backend and a passing release validation, so their exit evidence is complete except owner approval.

## Merged to main (2026-12-07)

| Pull request | What it added |
|---|---|
| [#3](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/3) | Everything on `alex/development` described in this report |
| [#4](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/4) | Overview shows HMDA mortgage coverage by release for counties and metros. Forecast and segment routes say why they are empty (no evaluable history, no ACS 5-year release, too few reliable markets) and name the ingest command that fixes it. The installation guide covers starting with Census and IRS sources when a proxy blocks FHFA, HMDA or BLS |
| [#5](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/5) | CSV export of the compare view. On a clean install, the forecast page counts the first issued forecasts as pending instead of showing an empty record; the overview's coverage table reflows on narrow screens |

**Lint (2026-12-08).** `ruff` is configured in `pyproject.toml`, pinned as a dev dependency and run by CI and `validate.sh`. The 93 existing findings were fixed without behavior changes. `httpx2` is a dev dependency, which removes Starlette's TestClient deprecation warning. 237 backend tests and 25 frontend unit tests pass.

## Third backend pass (2026-12-06, `alex/backend-intelligence`)

Summary: [handover](handover.md#third-backend-pass-2026-12-06-branch-alexbackend-intelligence). Benchmarks (warm, in
process, 15 runs, snapshot `snap-ad524afffd000e96`, transform version 5, Apple arm64):

| Route | p95 ms |
|---|---|
| Screen, counties, 2 filters and a sort | 71 |
| Screen, metros, as of 2025-06-30 | 41 (p50) |
| Distribution (3,201 counties) | 29 |
| Relationship with 3,196 scatter points | 99 |
| Data quality (398 series) | 256 |
| Price-risk history, one metro | 70 (single request) |
| School district detail (was 80 ms before the narrowed query) | 18 |
| School district rankings, Texas | 35 |

- The slowest route is still the expansion event study, at 708 ms (unchanged, research gate).
- Peak RSS is 233 MB (195 MB before; the larger set of routes exercised).

## Second backend pass (2026-12-06, `alex/backend-intelligence`)

Summary and integration status: [handover](handover.md#second-backend-pass-2026-12-06-branch-alexbackend-intelligence).

Benchmarks (warm, in process, 20 runs, snapshot `snap-ad524afffd000e96`):

| Route | p95 ms |
|---|---|
| Index rankings | 5.5 |
| Opportunity for counties as of 2024-06-30 | 9.1 |
| One geography's indices | 5.4 |
| Freshness | 77 |

- The first index request per snapshot builds the table, in about 0.7 s.
- Other routes are unchanged; the slowest is the expansion event study, at 726 ms.
- Peak RSS is 195 MB.

Other results:

- **Covariate research:** about 8 s for four covariate sets.
- **Backup verify:** 2.3 s over 2.4 GB.
- **Leakage checks:**
  - Walk-forward truths are observed by the origin.
  - Covariates enter only by their first-availability date.
  - Expansion revisions count from their revision date (enforced by a register test).
  - Forecasts stay under 12 months on both clocks (asserted at run time and in the sweep).

## Backend intelligence pass (2026-12-06, `alex/backend-intelligence`)

| Commit | Area | Result |
|---|---|---|
| `e931d89` | Data | BPS, QCEW and PMMS ingested through the existing validated, content-addressed pipeline. Realtor.com gated. Transform version 3: 123,375 BPS, 132,114 QCEW and 4,747 PMMS rows |
| `6e7c4f3` | Indices | Buyer demand, seller pressure, liquidity, migration, affordability, supply-demand imbalance, risk and opportunity; 0.3–0.8 s per geography type cold, under 10 ms cached |
| `feede63` | Validation | 8 June origins for buyer demand, 2018–2025 (the inputs are not available as of earlier origins). Mean Spearman with later 9-month FHFA change: buyer demand 0.160 (95% CI −0.073 to 0.394); momentum baseline 0.431 (0.300 to 0.562). Difference −0.197 (−0.365 to −0.028) |
| `b5eb8ea` | Operations | Freshness monitor and proposed thresholds |
| `aebf011` | Docs | Architecture, methodology, operations, owner items 13, 18 and 19, frontend API note |
| `17b4ef2` | Expansion | Citation corroboration and county outcome comparison |

Forecast evaluation on the new snapshot, unchanged in method (test window, selected models, 80% intervals):

- Property-value change, purchase-only:
  - skill against no change: 0.40, 0.47 and 0.47 at 1, 2 and 3 quarters;
  - Diebold–Mariano p < 0.001, 0.0009 and 0.006;
  - coverage 0.80, 0.76 and 0.75 (SE 0.03 to 0.08).
- All-transactions: skill 0.24 to 0.40, p ≤ 0.006, coverage 0.76 to 0.78.
- Population, one year: skill 0.11 and coverage 0.63 on 4 origins. That is under-covered, so it stays experimental;
  2 to 5 years have too few test origins.

## Core engine audit (2026-12-06)

An independent pass over the core engine (forecasting, as-of handling, comparisons, HMDA, serving performance, tests), on `alex/development` from `0efff30`. Antigravity's intelligence modules were not changed; one finding there is handed off below. Each fix is its own commit with a regression test that fails on the old code.

| Commit | Area | Finding | Fix and evidence |
|---|---|---|---|
| `06811ef` | Forecast selection (leakage) | The selection window was defined by origin, so origins just before the test window (for example 2014Q4 at three quarters) were scored on truths from inside it when choosing the model and interval method | The selection window now holds only cases whose truth period ends before the test window; straddling cases are in neither window. Rerun on the real snapshot: no selected model, interval method or status changed. `FORECAST_VERSION` 5 |
| `06811ef` | Interval calibration | Coverage was reported without uncertainty. Cases at one origin share shocks, so 5,000 cases carry the information of about 45 origins | `interval_coverage_se`: clustered by origin with Bartlett lags to h − 1. Property-value coverage 0.75–0.80 is within about one standard error (0.02–0.08) of nominal. Adaptive intervals (γ 0.05–0.5) were rechecked: at 2–3 quarters they raise coverage but worsen the interval score by 7–59%, so the empirical method stays ([evaluation](research/model-evaluation.md)) |
| `b4997f7` | As-of (look-ahead) | The home-price-momentum signal filtered FHFA rows by first-publication date. FHFA revises all history each release, so an as-of view showed today's revised index as if known then | Uses the strict release date like every other route. FHFA has no verified date, so it is hidden for any as-of date (owner item 9 proposes accepting the retrieval date) |
| `daf8131` | As-of | Segments skipped the as-of check when the ACS release had no availability date | Unknown dates now never satisfy an as-of date |
| `c07ee36` | HMDA national | The state and national `loans_without_county` flag counted every LAR record without a county (296,190 of 12.26M), not eligible loans | Counts eligible loans: 3,248 lack a county, 933 also lack a state. The build summary reports both. The previous progress report repeated the wrong figure |
| `cc0e232` | Comparisons | `/compare` ran the Census independent-samples test on nested pairs (a county and its metro, state or the nation) | Pairs carry `overlap`; overlapping pairs are not tested and the UI says so |
| `423dde5` | Performance | Peer percentiles, rankings and maps scanned all 4.4M observation rows: the file is ordered by geography | A metric-ordered copy (23 MB, +4 s build). County signals 253 → 63 ms, county map 74 → 28 ms, county JSON report 275 → 150 ms (warm p50) |
| `e4e3015` | Tests | Report narrative, the prospective route, the forecast CLI and several validation branches were untested | Branch coverage 91% overall, 94% outside the intelligence modules |
| `bf8b4e4` | Release checks | The real-data route sweep was a one-off | `scripts/sweep.py`, run by `validate.sh` |

**Checked and found sound.**
- Walk-forward training, interval pools and adaptive updates use only truths observable at each origin; ridge standardization is fitted on training rows; the Diebold–Mariano test works on origins with HAC lags.
- No observation in the snapshot is marked available before its period ends, and no route returned a value from a later release in the sweep.
- HMDA 2024 nationwide: all 392 metros equal the sum of their member counties; the nation equals the states plus the 933 loans without a state; age distributions plus unreported ages equal the eligible count at every level; cohort rules match between the national file and the county extracts.
- Rankings and maps use one release and period; ACS change signals compare one geography vintage only, consecutive 1-year or non-overlapping 5-year windows.

**Handed to Antigravity (intelligence modules, not changed here).** `backend/app/intelligence/power.load_panel(available_by=…)` filtered on first-publication dates, so an as-of event study used later FHFA revisions. Fixed after the merge in `55a921f` (below).

## Final corrective pass (2026-12-06)

Findings from Antigravity's independent release audit, each reproduced by a test that fails on the old code before the fix. Validation, benchmarks and coverage below are at `de6774d`.

| Commit | Finding | Verdict | Fix and evidence |
|---|---|---|---|
| `2aba91d` | Expansion `as_of` leakage | Confirmed. With `as_of`, events, summary and event study dropped only later announcements; they still showed today's status, later milestones and history, later evidence, revised figures and realized outcomes, and the event study excluded events cancelled after `as_of` and used anchor dates after it | `as_of_view` rebuilds each event from dated facts: "reported" at the announcement, then status-history entries and milestones dated on or before `as_of` (later stage wins on the same day); an undated current status counts only from the register's verification date (2026-12-06). Later milestones, history, evidence and realized figures are removed; figures revised later fall back to the initial announcement. Used by the event list and detail, the summary, status filters, `exclude_cancelled` and event-study anchors. Example: Toyota Plano is `confirmed` as of 2015, `operational` from 2017-07-01 |
| `ddf00eb` | CCD 052 ZIP member selection | Confirmed: the membership parser used the EDGE hint `_lea_county`, so a 052 archive with a documentation member beside its CSV failed | Selects the `052` member, as the directory parser selects `029` |
| `24a1d65` | School district institutional inputs, ranks, `change_metric` | Confirmed, all three: the flag used 2020–2024 shares (published 2026) for an as-of 2025 ranking; ranks and percentiles were computed before flagged districts were excluded; `change_metric` took any string | Strict `available_from` for the flag inputs in rankings and detail; ranks and percentiles recomputed over the remaining districts (same semantics as SQL `rank()` and `percent_rank()`); `change_metric` must be a catalogued ACS metric (404 `unknown_metric`, 422 `invalid_change_metric`) |
| `ac8c8fa` | SQL path handling | Two sites still escaped paths by hand (national HMDA extraction, school district export); not exploitable | Both use `path_literal`; a test exports under a quoted path |
| `de6774d` | FHFA derived summary identifiers | Confirmed in the build summary only: keys `parent:metric` would merge two frequencies of one metric. Observation rows were never affected | Keys are `parent:metric:frequency`. The existing v2 build of `snap-18ef46a8de0ed31f` keeps its summary (not rewritten: builds are immutable); the next build writes the new keys |
| this commit | Stale figures in the docs | Confirmed | Test counts, coverage, accessibility counts and benchmarks updated below and in the README, installation guide, checklist and [handover](handover.md) |

The retrospective expansion results (no `as_of`) are unchanged by these fixes.

## Integration of `alex/agy-final-audit` and its review (2026-12-06)

**Merge.** Antigravity finished `alex/agy-final-audit` at `b4d7279` with a clean tree; its milestones are `af17989`, `1222430` and `b4d7279`. Recovery branches `backup/pre-integration-dev-f836180` and `backup/pre-integration-agy-final-b4d7279` were created first. Merge `0505f36` keeps the audited 87-event register and the school district improvements unchanged.

**The five core defects in [the review](reviews/2026-12-06-agy-independent-review.md), checked against this branch.** Each fix is its own commit with a test that fails on the old code.

| # | Review finding | Verdict | Commit and evidence |
|---|---|---|---|
| 1 | FHFA metros missing (Dallas, Atlanta, Los Angeles, Detroit, Washington and others) | Confirmed. The cause is not title matching: for the 13 metros the 2023 delineation splits into metropolitan divisions, FHFA publishes only the 37 division series and no parent index. All 37 division titles match the delineation | `5af4da0`, `491903c`, `88f6382`: the parent is derived from all of its divisions with fixed ACS owner-occupied-unit weights, on FHFA's base period, `observation_type = derived` ([methodology](methodology.md#comparability)). All-transactions for 13 parents, purchase-only for 10 (Boston, Chicago and San Francisco each have a division without it, so none is derived). 3,959 rows; the metro panel has 386 metros instead of 373. Transform version 2 builds to a new directory, `processed/<snapshot>/v2/`, leaving v1 untouched |
| 2 | Momentum as-of used first publication; the peer CTE ignored as-of | First part already fixed in `b4997f7`. Second part confirmed | `06adfbd`: the peer set uses the same availability filter as the subject |
| 3 | `_latest_release` tie order; `_validate_metric` passed uncatalogued codes | Tie order: not a defect (a total order: period, availability, release id), now documented. Uncatalogued codes: confirmed. One existed in real data, `irs_outflow_agi` | `4302b38`: catalogued and named; the API refuses any uncatalogued code; the sweep fails if a build produces one. The API fixture used a code the pipeline never writes and now uses the real one |
| 4 | Segment medians include low-reliability members | Confirmed and material: county segment 1 has 2,268 members, 997 fitted; its fitted median population is 97% higher | `edacc88`: `fitted_medians` beside `medians` (segments version 3); the page shows both counts and lets the reader choose |
| 5 | Parquet paths in SQL not escaped | Confirmed: a data directory named with an apostrophe broke every view and write | `79d5e69`: bound parameters where DuckDB accepts them, `path_literal` elsewhere, in core and intelligence code alike; a test serves, forecasts and writes from `o'brien data` |

**Historical analysis cannot see future revisions.** Found in this pass: the expansion event study's `as_of` used first-publication dates (`coalesce(first_available_from, available_from)`), so an as-of study read FHFA values revised in 2026 (the item handed to Antigravity in the core audit, still open on its branch, whose test asserted the leak). `55a921f` applies the strict release date. Every as-of path now uses `available_from`: profiles, series, rankings, maps, compare, signals and their peers, segments, forecasts, reports, school districts and the event study. The remaining uses of `first_available_from` are the forecast backtests, which are labeled retrospective and flagged `revised_vintage_values` by design. The sweep checks every route at three as-of dates.

**Statistical methodology, checked independently.**
- Expansion event study: the matching features use only pre-treatment periods; controls with any event within ±(pre + post) periods are blocked; placebo inference uses leave-one-control-out differences; the leave-future-out evaluation uses only events whose post window ended before the evaluated event's base period. All correct. One fix: the calendar-clustered p-value used the normal reference with 8–28 clusters; `8f4d003` uses Student t with G − 1 degrees of freedom. Noted, not changed: `cum_pre` duplicates the sum of the step features, so the matching weights the cumulative pre-trend twice; clustering by exact event period ignores correlation between adjacent periods with overlapping windows.
- School district premium study (disabled, out of scope): the within-market WLS estimator and CR1 errors are correctly formed. The CR1 scale counts the absorbed market effects although markets are nested in clusters, which is conservative. The reported HC1 errors ignore both, so they understate uncertainty; the clustered errors are the ones to read. Not changed while the study is disabled.

**Empirical expansion analysis on the corrected panel** ([details](intelligence/corporate-expansion-progress.md#7-re-evaluation-after-the-fhfa-coverage-fix-alexdevelopment-2026-12-06)). The 9 events in divided metros now enter. Default specification: 57 international events, +0.64% abnormal 4-quarter change, placebo p = 0.087, calendar-clustered p = 0.085, pre-trend p = 0.025 (parallel trends not supported), below the 1.03% minimum detectable effect. On v1 the same code gave +0.87% (p = 0.024) on 48 events. The 9 added events average −0.23%. No specification improves out-of-sample prediction. No evidence of an effect at this sample size.

**Rebuilt datasets.** `snap-18ef46a8de0ed31f` was rebuilt as transform version 2 (about 90 s), then forecasts (version 5, 25 s) and segments (version 3). Forecast models and statuses are unchanged; property-value test cases grew by about 460 from the derived metros, and purchase-only 80% coverage is 0.798, 0.757 and 0.753 at 1–3 quarters (standard errors 0.025, 0.047, 0.075).

## Integration of the intelligence modules (2026-12-05)

**Before the merge.**
- `alex/development` was at `84a0dd4` and `alex/agy-intelligence` at `d52195c`, both from base `4234fb5`. Both working trees were clean. Antigravity's worktree is `../RE-Engine-AGY` (a sibling of this repository); it was not modified.
- Recovery branches: `backup/pre-integration-dev-84a0dd4` and `backup/pre-integration-agy-d52195c`. Before the second merge: `backup/pre-integration-dev-44f3b6a` and `backup/pre-integration-agy-846c20d`.
- The three Antigravity commits match its integration guide. A dry-run merge showed no conflicts. `main.py` and `Shell.tsx` carry both sides' changes.

**Merge and integration commits.**

| Commit | What |
|---|---|
| `d121174` | `merge --no-ff` of `alex/agy-intelligence`: 28 files, both implementations preserved |
| `8527d0a` | Owner gates, scope and point-in-time fixes found in review (below) |
| `d6fe86f` | Approval-gated NCES catalog entry and school district build hook |
| `5c56288` | Columnar school district export (13.5 s → 0.13 s for 13k districts); clearer as-of answer |
| `295b347` | Segment, report and intelligence routes in `scripts/benchmark.py` |
| `95e35e9` | `validate.sh` honors `RE_DATA_DIR` (found by the clean-clone check) |
| `829afbf` | Merge of Antigravity's later `846c20d`. It had the same panel fix plus a schema test. Conflicts were in one test file and two intelligence docs; both sides were kept |

**Found in review and fixed.**
- **D5 bypass.** The expansion page and navigation exposed event-study output while D5 (UI exposure) is open. The API now refuses every expansion route with 403 `owner_approval_pending` unless the operator sets `RE_RESEARCH_PREVIEW=1`. The page then shows the pending decisions.
- **Out of spec.** `premium-analysis` estimated school "premiums" on home values, which the school district spec excludes (steering risk). The route now answers 403 `out_of_approved_scope` and the tab is removed. The code and its unit test stay for an owner and legal decision.
- **Provenance.** The register called its 76 events "verified", but 72 cite only a publisher's front page or news index, all with the same retrieval date. Events now carry `evidence_specific`, the summary counts them, and the UI says "Draft announcement register (unreviewed)".
- **Point in time.** With `as_of`, the event study filtered events but still scored outcomes published later. It now also limits outcomes (`load_panel(available_by=…)`). District detail ignored `as_of` and mixed ACS 1- and 5-year values; it now honors both.
- **Misleading defaults.** The institutional flag showed "Clear" when its inputs do not exist. It is now `null`, shown as "Not assessed". A missing crosswalk is a notice that names P2 D1, not an error.
- **Broken panels.** `fhfa_county_annual` and `pep_metro_v2025` always returned no data (wrong category and release id).

## Real-data validation (snapshot `snap-18ef46a8de0ed31f`)

These checks ran on the real snapshot, not on fixtures. The backend and unit suites use synthetic fixtures; the Playwright suites and the sweep below use real data.

- **Committed route sweep (2026-12-06, after the audit).** `scripts/sweep.py`, now part of `validate.sh`, made 200 requests across the same geographies and as-of settings: 138 answered 200, 51 answered 404 and 11 answered 403, every one with an expected code. No 5xx, no `available_from` after `as_of`, every property-value horizon under 12 months, every forecast response labeled experimental. No observation in the snapshot is marked available before its period ends.
- **Route sweep (2026-12-05).** Every GET route, 35 of the 37 routes, was called. The other two are the token-protected operator routes, `POST /data/refresh` and `GET /jobs/{id}`, which the backend tests cover. Each was called for 7 geographies (nation, state, two counties including Bedford County VA, two metros, a school district) at 3 as-of settings (none, 2023-06-30, 2019-01-01): 265 requests.
  - Results: 218 answered 200, 46 answered 404 and 1 answered 403 (the premium study). There were no 5xx errors.
  - Every 404 was checked by its code: `forecasts_postdate_as_of`, segments or ACS not yet available at that date, no signals for school districts, the missing NCES crosswalk (D1), or no metric for that geography.
  - No `available_from` later than `as_of` appeared anywhere.
  - Every property-value forecast was under 12 months ahead, and every forecast response carried the experimental note.
- **Browser, real data.** 49 Playwright tests passed:
  - journeys over every page, including expansion and school districts;
  - geography selection;
  - as-of filtering, including the expansion register;
  - forecast warnings, CSV export and reports;
  - 19 axe WCAG 2.1 A/AA scans and 12 checks of reflow at 320 px.
- **Gate check.** With the preview off, the expansion API returns 403 and the page shows the approval notice (a manual check plus a Vitest test).
- **Event study on real FHFA metro data.** This is research output, run with the preview on. After the FHFA division fix (2026-12-06), 57 international events map to 386 metros, 2000Q1–2026Q3. The mean abnormal 4-quarter house-price change is +0.64%, placebo p = 0.087, calendar-clustered p = 0.085, and the pre-trend test fails: not significant and not interpretable as an effect. It is an association, not a causal effect. The earlier figure, +0.80% (p = 0.071) on 41 events and 373 metros, left out the largest markets ([re-evaluation](intelligence/corporate-expansion-progress.md#7-re-evaluation-after-the-fhfa-coverage-fix-alexdevelopment-2026-12-06)).
- **School districts, Texas.** Rankings of moved-from-another-state rates for 19 unified districts (ACS 1-year 2025) put Killeen ISD first. Killeen is the military-base case the D2 flag is meant for. The flag shows "Not assessed" because B26001 is not ingested.

## Data (snapshot `snap-18ef46a8de0ed31f`)

The snapshot holds about 2.1 GB of raw data, which builds to 97 MB of processed output (transform version 2), including the metric-ordered copy, forecasts and segments. The total is 4.44M observations.

| Source | Observations |
|---|---|
| ACS 1-year 2018–2025 (2018 and 2019 are prototype releases; no 2020) and 5-year 2015–2019 (prototype) and 2020–2024 | 2.02M |
| PEP vintages 2011–2025 | 1.77M |
| IRS county and state migration, 2018–19 through 2022–23 | 281k |
| FHFA HPI (national, state and metro series, including 3,959 derived rows for the 13 metros published only as divisions; annual county indexes 1975–2025) | 295k |
| HMDA 2024 nationwide (One Year file, 12.26M records, 3.05M eligible first-lien home purchases) plus county extracts 2018–2024 for the sample counties | 41k |
| BLS LAUS (52 states, 7 counties, 2 metros; 2017-01 to 2026-10) | 31k |

**Geography coverage.**
- Nation, 52 states, about 3,220 counties and 393 metros (OMB 2023).
- School districts from ACS: about 10,900 unified, 1,980 elementary and 500 secondary.

Reconciliations are recorded in [0002](decisions/0002-data-infrastructure.md). Examples:
- Travis County IRS 2021–22 net is −9,351.
- PEP metros match the published CBSA estimates for 387 of 387.
- National HMDA 2024 matches the county extracts exactly (counts and medians) for 6 of the 7 sample counties. The 7th, 09003, is the legacy Hartford code, which is absent from the 2024 file. Of the 3.05M eligible loans, 3,248 have no county code (933 of them no state either). They count in the state and national totals only. The file as a whole has 296,190 records without a county; an earlier version of this report gave that figure for eligible loans, which was wrong (corrected in `c07ee36`).
- The 2025 ACS home-value top code and the 2013 code-preserving boundary changes are recorded in 0002.

## Benchmarks

Measured 2026-12-05 and, after the core audit, after the integration (transform version 2) and again after the final corrective pass, 2026-12-06 on an Apple M2 (8 GB), macOS 26.2, Python 3.12.16 and Node 22.22.2, against `snap-18ef46a8de0ed31f` (national HMDA included). Concurrency was last measured on `snap-91d89872f4c90d81`. Rerun with `bash scripts/benchmark.sh` (Node must be on `PATH` for the page-load step).

| Step | Wall time | Peak RSS | Target |
|---|---|---|---|
| HMDA national download (666 MB) | 111 s | 47 MB | — |
| HMDA national ingest validation (CRC of 4.6 GB, header and sample rows) | 5.6 s | — | — |
| HMDA national extraction (first build only; then cached) | 69 s | 380 MB | — |
| Build processed snapshot, extraction cached | 77 s; 81 s with the metric-ordered copy; about 90 s at transform version 2 (2026-12-06; 88 and 92 s in two runs) | 1.45 GB; 1.58 GB | bulk processing, < 4 GB |
| Build processed snapshot, uncached | 145 s; 152 s in the clean clone (2026-12-06) | 1.55 GB; 1.31 GB | < 4 GB |
| Forecast run (3 targets, 3 interval methods, DM tests, ledger) | 24 s (version 5) | 1.64 GB | — |
| API cold start (after the merge) | 51 ms | — | — |
| In-process serving, all routes incl. intelligence | — | 195 MB (2026-12-06, transform version 2; same after the final pass) | < 4 GB |
| School district export, 13k districts (synthetic, `scripts/benchmark_intelligence.py`) | 0.13 s (was 13.5 s) | — | — |
| Event study, 150 metros × 40 events × 999 placebos (synthetic) | 4.2 s | 233 MB (whole script) | — |
| Power simulation route (real panel, 10 trials) | 3.0 s | — | — |

**API latency, one client.** Warm, 20 runs per route. Where a route was rerun on 2026-12-06 after the metric-ordered copy, the earlier figure follows in brackets.

| Route | p50 | p95 |
|---|---|---|
| health | 3 ms | 3 ms |
| profile | 15 ms | 16 ms |
| compare (3 metros) | 18 ms | 18 ms |
| migration | 26 ms | 27 ms |
| signals (metro) | 67 ms (108) | 69 ms |
| rankings | 35 ms | 35 ms |
| forecasts | 7 ms | 7 ms |
| series | 11 ms | 11 ms |
| county map values | 49 ms (99) | 50 ms |
| CSV export | 29 ms | 30 ms |
| county boundaries (1.5 MB) | 6 ms | 6 ms |
| segments (county) | 2 ms | 2 ms |
| segment and 10 peers, with 200-draw robustness | 73 ms | 79 ms |
| market report, HTML (metro) | 102 ms (144) | 104 ms |
| expansion events (50) | 21 ms | 21 ms |
| expansion event study (real FHFA metro panel, 199 placebos + sensitivity) | 703 ms (514 before the panel grew to 386 metros and 57 events) | 712 ms |
| school district rankings (Texas) | 33 ms | 34 ms |
| school district detail | 39 ms | 49 ms |
| market report, JSON (county) | 150 ms (275) | 151 ms |
| observations, one metric for all counties (500 rows) | 38 ms (91) | — |
| rankings, Texas school districts (ACS 5-year) | 28 ms | 28 ms |

**Browser page loads** (Playwright, Chrome, `E2E_PERF=1`; rerun 2026-12-06 after the integration, earlier run in brackets). The final-pass run at `de6774d` was within noise: profile 210 ms cold, comparison 192 ms, forecasts 140 ms, county map 1,222 ms.

| Page | Cold | Warm | Target |
|---|---|---|---|
| Profile (metro) | 248 ms (238) | 93 ms | < 2 s |
| Comparison (3 metros) | 182 ms (175) | 122 ms | < 2 s |
| Forecasts (metro) | 144 ms (140) | 110 ms | < 2 s |
| County map (3,222 counties) | 1,227 ms (1,240) | 1,184 ms | < 3 s |

**Concurrency.** Mixed routes against a uvicorn server on loopback, 2 DuckDB threads per connection.

| Clients | Throughput | p50 | p95 | Max |
|---|---|---|---|---|
| 1 | 28 req/s | 17 ms | 102 ms | — |
| 4 | 64 req/s | 29 ms | 280 ms | — |
| 16 | 93 req/s | 87 ms | 493 ms | 812 ms |

Before the DuckDB thread cap, the 16-client p95 was 1.33 s.

## Test coverage

Branch coverage of `pipelines/` and `backend/app/`, measured 2026-12-06 at `de6774d` with 234 backend tests (earlier: 227 after the integration, 214 after the core audit, 204 after the first merge, 180 before it). coverage.py runs as a one-off tool and is not a project dependency:

```sh
uv run --with 'coverage[toml]>=7.6' coverage run --branch --source=pipelines,backend/app -m pytest -q -p no:cacheprovider
uv run --with 'coverage[toml]>=7.6' coverage report -m
```

| Area | Statements and branches covered |
|---|---|
| All measured code | 91% (90% after the integration, 91% after the core audit; `intelligence/power.py` is the lowest at 58%) |
| Everything outside the intelligence modules | 95% (94%); `fhfa/divisions.py` 97%, `common/sql.py` 100% |
| `pipelines/` | 92% |
| `backend/app/` | 90% (88% after the merge) |
| Core modules raised by the audit | `reporting/render.py` 76 → 98%, `forecasting/run.py` 91 → 98%, `api/forecasts.py` 92 → 98%, `api/v1.py` 89 → 93%, `analytics/stats.py` 91 → 100% |
| Intelligence: `intelligence/expansion.py` 92%, `intelligence/school_districts.py` 83%, `pipelines/intelligence/` 76–90%, `api/expansion.py` 82%, `api/school_districts.py` 68% | The lowest are the disabled premium analysis (no route) and the power-analysis CLI |
| `pipelines/build.py` | 95% (including the school district hook) |
| Ingestion guards: `pipelines/common/` validation, observations, snapshot, manifest | 100% (validation was 85%, snapshot 94%) |
| Build orchestration, `pipelines/build.py` | 93% (was 80%) |
| ACS transform, `pipelines/census/acs.py` | 89% (was 85%) |
| HMDA county and national, IRS migration | 94–99% |

Tests now cover each failure path of these guards:

- `test_integrity_guards.py`: every quarantine reason, CRC corruption and tampered artifacts, writer rejections, duplicate keys, refused promotions, atomic-write cleanup.
- `test_acs.py`: malformed and duplicate rows, unparseable cells, zero denominators, a missing geography list.
- `test_snapshots.py`: a failed build leaves no partial directory, and the build CLI.

Uncovered lines that remain are mostly defensive branches for source layouts no current release uses. The lowest modules are the report renderer (76%; its HTML branches are covered by the browser journey) and `intelligence/power.py` (58%: the power-simulation CLI; its `load_panel` as-of filter is tested).

## Security and privacy review

| # | Area | Finding | Status |
|---|---|---|---|
| 1 | SQL injection | All user values are bound parameters. Interpolated SQL fragments come from fixed strings or `Literal` enums. | OK |
| 2 | Path traversal | Snapshot ids are regex-checked and must be listed. Boundary types are an enum. File paths never come from requests. | OK |
| 3 | CSV formula injection | Text cells starting with `= + - @ \t \r` are prefixed with `'`. | OK, tested |
| 4 | Network exposure | Loopback bind by default. Non-loopback Host headers are rejected (DNS rebinding). No CORS. The only mutation route (refresh) is disabled unless `RE_ADMIN_TOKEN` is set and checks a Bearer token in constant time. The UI is served with a strict CSP and `frame-ancestors 'none'`. | OK, tested |
| 5 | Error disclosure | Unexpected errors return an opaque `internal_error`. Job errors redact key and token query parameters. | Fixed this session, tested |
| 6 | Resource limits | Bounded `limit` values, required filters, a 100k-row export cap, and a DuckDB memory limit and thread cap. No rate limiting. | Accepted for single-user local use |
| 7 | Secrets | No credentials in the repo. `.env` is ignored. `BLS_API_KEY` is read from the environment, sent in the request body only, and never written to manifests, raw files or job records (tested). | OK, tested |
| 8 | Dependency vulnerabilities | `pip-audit` and `npm audit` report none (2026-12-06). Run by `scripts/validate.sh --audit` and CI. | OK |
| 9 | Data-dir paths in SQL | Paths are bound parameters where DuckDB accepts them and quoted with `path_literal` elsewhere (`79d5e69`). A data directory with an apostrophe works. Never from requests. | Fixed, tested |
| 10 | Fair housing and privacy | Aggregates only. HMDA race, ethnicity and sex fields are never read. Signals are descriptive with no scores. The school spec excludes quality data and admission claims. Forecasts are labeled experimental. | OK |
| 12 | Core audit changes (2026-12-06) | The comparison overlap lookup binds its metro ids; the metric-ordered view name is fixed; `scripts/sweep.py` runs in-process with no network. No new route or mutation. | OK, tested |
| 13 | Integration changes (2026-12-06) | No new route or mutation. The FHFA derivation reads only the snapshot's own files. Metric codes are now checked against the catalog before any query, so a code outside `configs/metrics.yaml` never reaches SQL. File paths are bound or quoted (row 9). The research gate (403 without `RE_RESEARCH_PREVIEW=1`), the premium study's 403 and NCES `approved: false` are unchanged and checked by tests and the sweep. | OK, tested |
| 11 | Intelligence modules (merged) | Routes use bound parameters, regex-checked or enum parameters, bounded `q`, `limit` and `trials`, and make no network calls. Expansion is behind a server-side research gate. The school premium study is disabled (steering risk). NCES enrollment parsers keep only totals and grade bands, never race, ethnicity or sex | OK, tested |
| 14 | Third pass (2026-12-06): screen, analytics, quality, risk, calculators, rollback | Read-only GET routes. Metric tokens are regex-checked (`[a-z0-9_]` with an optional `@category`) and catalog-checked before any query; thresholds are parsed numbers; every value is bound. Bounded: at most 6 filters, 8 metrics, 3 sort keys and 5 shocks, `limit` ≤ 500, CSV ≤ 10,000 rows (formula-safe). Calculators read no data. Rollback is a CLI under the ingest lock, re-verifies hashes and deletes nothing. The as-of disclosure rewrites only this API's own JSON envelopes. No new mutation route, no network call, no secret. | OK, tested |

## Interface changes in this stage

All are additive. No field was removed or renamed, and existing clients keep working.

| Interface | Change |
|---|---|
| `GET /forecasts/targets`, forecast records | New `validation_status` value `skill_not_significant`; new field `test_dm_pvalue_vs_naive` (null for baselines and pre-version-3 runs). Test metrics come from the `status_basis` slice when present |
| `forecast_evaluations` | New columns `dm_stat_vs_naive` and `dm_pvalue_vs_naive`; new slices `regime=regular`, `regime=break` and `status_basis` |
| Prospective record (`/forecasts/targets` notes and the ledger summary) | `pending`, `next_target_period`, `matured_origins`, ledger integrity problems |
| `GET /geographies/{type}/{id}/segment` | `peers[].robustness` and `peer_robustness` (null for segment runs before version 2) |
| `GET /geographies/county/{id}` | `series_breaks` can now hold `event: boundary_changed` (family `census_change_list`) |
| Observation quality flags | `unrecognized_censoring_code` (ACS home value). Population forecast case flag `boundary_change` |
| HMDA observations | Release ids `hmda_2024_one_year` with flags `national_file`, `available_from_last_modified` and `loans_without_county` |
| Versions | `FORECAST_VERSION` 5, `SEGMENTS_VERSION` 2 (3 after the integration) and `TRANSFORM_VERSION` 2 (after the integration). The ledger keeps every earlier version's files |
| `GET /forecasts/targets`, forecast records (2026-12-06) | New `test_interval_coverage_se` (null before version 5); `forecast_evaluations` gains `interval_coverage_se` |
| `GET /compare` (2026-12-06) | `differences[].overlap` (true, false or null). Overlapping pairs now have `significant_90: null` |
| HMDA observations (2026-12-06) | `loans_without_county:<n>` now counts eligible loans; the build summary adds `eligible_without_county` and `eligible_without_state` |
| Processed snapshot (2026-12-06) | New `observations_by_metric.parquet`, the same rows ordered by metric; older snapshots get a view over `observations` |
| As-of behavior (2026-12-06) | The home-price-momentum signal is absent for any as-of date (FHFA has no verified release date); segments with an undated ACS release answer 404 for any as-of date |
| Scripts | New `scripts/sweep.py`; `validate.sh` runs it |
| New: `/api/v1/intelligence/expansion/*` (merged) | `events`, `events/{id}`, `summary`, `event-study`, `power`. All answer 403 `owner_approval_pending` without `RE_RESEARCH_PREVIEW=1`. Events carry `evidence_specific`; the summary carries `evidence_specific_events` |
| New: `/api/v1/intelligence/school-districts/*` (merged) | `status`, `in-market`, `rankings`, `{geo_type}/{geo_id}/detail` (`product`, `as_of`). `premium-analysis` answers 403 `out_of_approved_scope`. `institutional_flag.flagged` may be `null` (not assessed) |
| `backend/app/intelligence/power.load_panel` | New optional `available_by` (point in time) |
| `configs/catalog.yaml` | New `school_districts` section, `approved: false` |
| Environment | New `RE_RESEARCH_PREVIEW` |
| Processed snapshot (2026-12-06, integration) | Transform version 2 in `processed/<snapshot>/v2/`. Metro FHFA rows for the 13 metros published only as divisions, `observation_type = derived`, flags `derived_from_metropolitan_divisions` and `division_weights:<release>`. `build.json` adds `transforms.fhfa.division_parents` and the exclusion count `metropolitan_division_for_parent` |
| Metrics (2026-12-06, integration) | `irs_outflow_agi` is catalogued. Uncatalogued metric codes answer 404 `unknown_metric` even when a snapshot holds them |
| `GET /segments` (2026-12-06, integration) | `segments[].fitted_medians`; `SEGMENTS_VERSION` 3 |
| Expansion event study (2026-12-06, integration) | With `as_of`, outcomes come only from releases available by then (strict `available_from`); FHFA metro panels therefore answer 404 `no_panel_data` for any as-of date until owner item 9 is decided. `calendar_clustered_p_value` uses Student t with G − 1 df |
| Expansion `as_of` (2026-12-06, final pass) | `events`, `events/{id}` (new `as_of` parameter), `summary` and `event-study` return each event as known on the date: status from dated history and milestones, later milestones, history, evidence and realized figures removed, revised figures replaced by the initial announcement. Status filters and `exclude_cancelled` use that status. `events/{id}` answers 404 for an event announced after `as_of` |
| School district rankings and detail (2026-12-06, final pass) | Institutional flags use only releases available by `as_of`; `rank` and `percentile` are recomputed after flagged districts are excluded; detail `change_metric` must be a catalogued ACS metric (404 `unknown_metric`, 422 `invalid_change_metric`) |
| `build.json` (2026-12-06, final pass) | `transforms.fhfa.division_parents` keys are `parent:metric:frequency` from the next build; the existing v2 build keeps `parent:metric` |

## MVP release readiness

**Engineering: ready for an owner-approved local MVP. Not releasable as approved: 0 of the required approvals are recorded.**

| Release check ([checklist](release-checklist.md)) | State |
|---|---|
| `validate.sh --audit` | Passes at `de6774d` (2026-12-06, after the final corrective pass): 234 backend tests; 24 unit tests; the static production build; the real-data route sweep (200 requests, no failures); 49 browser tests on real data with 1 skipped (performance, run by `benchmark.sh`); pip-audit and npm audit clean. Earlier passes at `97758bb` and `bf8b4e4` |
| Clean clone, full re-download | 2026-12-06 at `bf8b4e4`, empty uv and npm caches, new data directory: every source but BLS downloaded and validated (2.2 GB); build 152 s, forecasts and segments ran; `validate.sh --audit` passed every step except the one browser test that needs BLS data. BLS was refused because the keyless daily quota was already used that day; [installation.md](installation.md) now gives the two-step ingest for that case |
| Clean clone install | Passes in 114 s with empty caches (commit `95e35e9`) |
| Runtimes | Python 3.12 (pinned), 3.13 and 3.14 run 234 tests (2026-12-06, at `de6774d`). Node 22.22.2 (pinned) and 24.14.1 run typecheck, unit tests and the build |
| PRD performance targets | Met (2026-12-06, transform version 2; rerun at `de6774d`). Pages under 250 ms cold, the county map 1.22 s (target 3 s), standard queries under 110 ms, the expansion event study 0.7 s, serving memory 195 MB (target 4 GB) |
| Security review | Current (2026-12-06, rows 12–13). The routes use bound parameters, regex-checked ids and bounded query sizes, and make no network calls. Parquet paths are bound or quoted (item 9) |
| Forecast labeling and horizon | Every forecast is labeled experimental. Property-value horizons are 1–3 quarters, at most about 7 months after the information date |
| Budget and scope | $0: public data only, no keys used, no paid services. Aggregate geographies only; HMDA protected fields are never read; no school ratings or premiums |
| Owner gates | All open: decision 0001 gates, P1–P6, the stack (0003). The application enforces the P1 gate itself and labels proposed policies as proposed |

**What an MVP release needs from the owner:** approve the release scope and sample markets (0001), the property-value forecast target, the stack (0003), and either approve or keep hidden the research modules (P1 D5, P2 D1–D2). Registering the BLS key (P4) is optional for an MVP.

## Open owner decisions

The one-page summary with recommendations is [owner-decisions.md](owner-decisions.md). Specific options and evidence for each blocked item are in [0004](decisions/0004-blocked-work-proposals.md). New since the last report: whether to accept the retrieval date as FHFA's availability date (owner item 9), since FHFA publishes no date the strict as-of rule can use.

- **Decision 0001 gates:** sample markets, hardware and budget, MVP split, credential registration, metric and display policies, and the workflow benchmark.
- **Credentials.** A free BLS API key unlocks BLS LAUS for every county and metro. The registration steps, which use an email address and an organization name, and the configuration are ready in [bls-api-key.md](bls-api-key.md). Nothing has been registered. The alternative is BLS flat files, which need a contact User-Agent. That path is implemented behind `bls_laus.bulk.approved` and `BLS_CONTACT`, and no contact is sent without approval.
- **Forecast targets.**
  - Approve or reject property-value change, which has retrospective evidence only.
  - Population growth at one year passes on 3 test origins (coverage 0.74 against 0.80) once base-change cases are reported separately. Two years and beyond lack test origins.
  - Real-time FHFA evaluation. Each daily refresh now stores every distinct FHFA release (content-addressed raw files), so a vintage archive accrues from 2026-12. Decide whether to evaluate on it once a year of vintages exists.
  - Decide whether to splice PEP across the 2010 and 2020 estimates bases.
- **Reliability display policy** (`configs/quality.yaml`, proposed). Rankings currently exclude CV above 30% by default.
- **Data scope.** National HMDA 2024 is built as proposed in P3. Confirm that scope. The 2018–2023 national files are pinned and dry-run tested; each year needs `approved: true`. Crosswalk approvals.
- **Indices.** The PRD's buyer demand index is a weighted score. Signals are descriptive with no scores by policy, so publishing an index needs an owner decision on scoring.
- **Corporate expansion D1–D5** (P1):
  - Event source. The 87-event register cites a specific release for every event (Antigravity's audit), but no analyst has verified it.
  - EDGAR contact header (not used).
  - Domestic scope (66 international and 10 domestic events are recorded).
  - Display of announced jobs and investment.
  - UI exposure. The API enforces research-only; `RE_RESEARCH_PREVIEW=1` is for local review only.
- **School districts D1–D3** (P2):
  - NCES and relationship-file sources. The file URLs are pinned in `configs/catalog.yaml`; set `approved: true`.
  - Military and group-quarters flagging: add B26001; the flag then shows its 10% proposal.
  - Exclusion of school performance data.
  - **New:** the merged home-value "premium" study is disabled as outside the spec (steering risk). Enabling it would need an explicit owner and legal decision.
- **UI stack.** Next.js, TypeScript, Tailwind and MapLibre are implemented as a proposed choice ([0003](decisions/0003-frontend-stack.md)).

## Next stage

1. **Owner decisions P1–P6** in [0004](decisions/0004-blocked-work-proposals.md). Each lists the work that follows approval.
2. **Corporate expansion register review:** replace index-page evidence with the specific release for each event, or drop the event, before any D5 decision. The event study's power analysis needs about 40 verified international events for a 2% effect.
3. **Task 8:** score the forecast ledger as horizons mature. The first one-quarter FHFA horizons (target 2026Q4) mature when FHFA publishes that quarter in early 2027.
4. **Expansion register:** analyst verification of the 87 events, then several times as many verified events before the event study can detect effects near 1% (its current minimum detectable effect).
5. **Owner action before release:** run [demo.md](demo.md) by hand (the PRD §27 journey) and record approvals; then merge approval for `main`.
