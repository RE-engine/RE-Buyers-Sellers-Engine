# Progress, benchmarks and audit

Updated 2026-12-06 on `alex/development` after an independent audit of the core engine (below), on top of the merge of Antigravity's intelligence modules (`alex/agy-intelligence`, merge `d121174`). Nothing is pushed; every commit is local only. All owner gates in decision 0001 and proposals P1–P6 are still open; they are summarized in [owner-decisions.md](owner-decisions.md).

## Status by plan task

| Task | State | Done | Remaining |
|---|---|---|---|
| 1 Feasibility (M0) | ~90% | Source and coverage evidence; metric and forecast go/no-go | Owner approvals |
| 2 Ingestion and snapshots | 100% | Validated, atomic, incremental, point-in-time; POST sources with env-only keys | — |
| 3 Geography | ~98% | Versioned keys, OMB 2023 metros, code-change breaks plus the Census list of code-preserving boundary changes (`configs/geography_changes.yaml`), boundaries, approval-gated crosswalks; the profile warns about changes | No crosswalk approved |
| 4 ACS analytics | 100% | 23 ACS metrics with MOE and reliability inputs; growth and demand pressure. Top codes checked against all 2018–2025 releases. The 2025 home-value top code (3,000,001) is recognized, and unknown codes are caught | — |
| 5 HMDA and IRS | ~98% | IRS national. HMDA 2024 nationwide from the pinned One Year file: 3,223 counties, 54 state-level areas, the nation and 392 metros. Integrity checks, reconciled with the county extracts and across levels, cached extraction | P3 approval of the national scope (built as proposed); earlier years not listed |
| 6 Read API | 100% | 23 routes incl. map, series, scenarios and operator endpoints; OpenAPI; contract tests | — |
| 7 UI | ~95% | Next.js static UI served by the API: overview, profile (8 tabs incl. peers with robustness, geography-change warnings), map, compare, rankings, segments, forecasts (DM p-values, real-time record), scenarios, data. Browser tests on real data: journeys, 17 axe WCAG 2.1 A/AA scans and 10 checks of reflow at 320 px | Owner sign-off on the stack ([0003](decisions/0003-frontend-stack.md), proposal P6 in [0004](decisions/0004-blocked-work-proposals.md)); P2 saved settings |
| 8 Forecasting | ~95% | Baselines, ridge, walk-forward, empirical and adaptive conformal intervals chosen by interval score, point-in-time gating. Diebold–Mariano significance gate (`skill_not_significant`). Base-change and boundary-change cases are reported, not calibrated on. A hash-verified forecast ledger is scored as forecasts mature. Selection sees no test-period truth; coverage carries a clustered standard error. API, UI. Version 5 | Household growth blocked; population 2–5 years lacks test origins; the real-time record needs matured horizons, the first in early 2027 |
| 9 Coverage and refresh | ~92% | National ACS, PEP, IRS, FHFA (including annual county indexes for 2,795 counties) and HMDA 2024. BLS LAUS for all states plus samples. Refresh script, job and admin endpoint ([coverage](research/coverage-report.md)). BLS key runbook ([bls-api-key.md](bls-api-key.md)) and request pacing | BLS counties and metros need the owner to register a key (P4) |
| 10 P1 analytics | ~88% | Change detection, peer ranks, rankings, mortgage scenarios ([spec](specs/scenarios.md)), segments and nearest peers with robustness to ACS sampling error ([spec](specs/segmentation.md)), market reports in JSON and printable HTML ([spec](specs/reports.md)) | Indices need the owner's scoring policy (P5); no composite is built without it |
| 11 Release validation | 100% | CI on Python 3.12 and 3.14 and Node 22 and 24, `validate.sh` (with audits and the real-data route sweep), `dev.sh`, end-to-end tests, benchmarks, install and operations docs, release checklist, [demo workflow](demo.md). Clean-clone install record. Branch coverage 91%, 94% outside the intelligence modules (see below) | — |
| Corporate expansion module | ~80% | Contracts, lifecycle with milestones and revisions, dedup pipeline, event study with matched controls, placebo inference, MDE and point-in-time `as_of`, power analysis, API, dashboard, browser tests ([spec](specs/international-corporate-expansion.md)). Research gate enforced by the API | D1–D5 (P1). The 76-event register is an agent-compiled draft (4 of 76 cite the specific release) and needs analyst verification before any result is used |
| School district module | ~75% | ACS district profiles, rankings, comparisons; intelligence rankings and detail with as-of; NCES EDGE/CCD parsers, comparability and enrollment tables; approval-gated catalog entry and build hook; dashboard, browser tests ([spec](specs/school-district-migration.md)) | D1 (P2): pin and ingest NCES files. D2: add B26001 and decide the flag. D3: outcomes stay out. The home-value premium study is disabled as outside the spec |

**Overall: about 93%** of the planned engineering scope, as the unweighted mean of the 13 rows (88% before the merge; the previous report rounded that to 90%). It is 0% of the required owner approvals.

M1–M3 now have a working UI over the real backend and a passing release validation, so their exit evidence is complete except owner approval.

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

**Handed to Antigravity (intelligence modules, not changed here).** `backend/app/intelligence/power.load_panel(available_by=…)` filters on `coalesce(first_available_from, available_from)`. For FHFA that is first-publication timing on revised values, so an as-of event study uses later revisions, the same issue fixed in the price-momentum signal. The event study is research-only behind the P1 gate, so nothing user-facing is affected today.

## Integration of the intelligence modules (2026-12-05)

**Before the merge.**
- `alex/development` was at `84a0dd4` and `alex/agy-intelligence` at `d52195c`, both from base `4234fb5`. Both working trees were clean. Antigravity's worktree is `/Users/alexpark/Projects/RE-Engine-AGY`; it was not modified.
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
- **Event study on real FHFA metro data.** This is research output, run with the preview on. 41 international events map to 373 metros, 2000Q1–2026Q3. The mean abnormal 4-quarter house-price change is +0.80%, placebo p = 0.071: not significant. It rests on the unreviewed register and is an association, not a causal effect. The FHFA county-annual and PEP panels run after the fixes.
- **School districts, Texas.** Rankings of moved-from-another-state rates for 19 unified districts (ACS 1-year 2025) put Killeen ISD first. Killeen is the military-base case the D2 flag is meant for. The flag shows "Not assessed" because B26001 is not ingested.

## Data (snapshot `snap-18ef46a8de0ed31f`)

The snapshot holds about 2.1 GB of raw data, which builds to 73 MB of processed output, including forecasts and segments. The total is 4.43M observations.

| Source | Observations |
|---|---|
| ACS 1-year 2018–2025 (2018 and 2019 are prototype releases; no 2020) and 5-year 2015–2019 (prototype) and 2020–2024 | 2.02M |
| PEP vintages 2011–2025 | 1.77M |
| IRS county and state migration, 2018–19 through 2022–23 | 281k |
| FHFA HPI (national, state and metro series; annual county indexes 1975–2025) | 291k |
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

Measured 2026-12-05 and, after the core audit, 2026-12-06 on an Apple M2 (8 GB), macOS 26.2, Python 3.12.16 and Node 22.22.2, against `snap-18ef46a8de0ed31f` (national HMDA included). Concurrency was last measured on `snap-91d89872f4c90d81`. Rerun with `bash scripts/benchmark.sh` (Node must be on `PATH` for the page-load step).

| Step | Wall time | Peak RSS | Target |
|---|---|---|---|
| HMDA national download (666 MB) | 111 s | 47 MB | — |
| HMDA national ingest validation (CRC of 4.6 GB, header and sample rows) | 5.6 s | — | — |
| HMDA national extraction (first build only; then cached) | 69 s | 380 MB | — |
| Build processed snapshot, extraction cached | 77 s; 81 s with the metric-ordered copy (2026-12-06) | 1.45 GB; 1.58 GB | bulk processing, < 4 GB |
| Build processed snapshot, uncached | 145 s; 152 s in the clean clone (2026-12-06) | 1.55 GB; 1.31 GB | < 4 GB |
| Forecast run (3 targets, 3 interval methods, DM tests, ledger) | 24 s (version 5) | 1.64 GB | — |
| API cold start (after the merge) | 51 ms | — | — |
| In-process serving, all routes incl. intelligence | — | 192 MB (2026-12-06) | < 4 GB |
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
| expansion event study (real FHFA metro panel, 199 placebos + sensitivity) | 514 ms | 529 ms |
| school district rankings (Texas) | 33 ms | 34 ms |
| school district detail | 39 ms | 49 ms |
| market report, JSON (county) | 150 ms (275) | 151 ms |
| observations, one metric for all counties (500 rows) | 38 ms (91) | — |
| rankings, Texas school districts (ACS 5-year) | 28 ms | 28 ms |

**Browser page loads** (Playwright, Chrome, `E2E_PERF=1`; rerun 2026-12-06).

| Page | Cold | Warm | Target |
|---|---|---|---|
| Profile (metro) | 238 ms | 98 ms | < 2 s |
| Comparison (3 metros) | 175 ms | 71 ms | < 2 s |
| Forecasts (metro) | 140 ms | 96 ms | < 2 s |
| County map (3,222 counties) | 1,240 ms | 1,151 ms | < 3 s |

**Concurrency.** Mixed routes against a uvicorn server on loopback, 2 DuckDB threads per connection.

| Clients | Throughput | p50 | p95 | Max |
|---|---|---|---|---|
| 1 | 28 req/s | 17 ms | 102 ms | — |
| 4 | 64 req/s | 29 ms | 280 ms | — |
| 16 | 93 req/s | 87 ms | 493 ms | 812 ms |

Before the DuckDB thread cap, the 16-client p95 was 1.33 s.

## Test coverage

Branch coverage of `pipelines/` and `backend/app/`, measured 2026-12-06 after the core audit with 214 backend tests (earlier figures: 204 tests after the merge, 180 before it). coverage.py runs as a one-off tool and is not a project dependency:

```sh
uv run --with 'coverage[toml]>=7.6' coverage run --branch --source=pipelines,backend/app -m pytest -q -p no:cacheprovider
uv run --with 'coverage[toml]>=7.6' coverage report -m
```

| Area | Statements and branches covered |
|---|---|
| All measured code | 91% (90% after the merge; the merged modules add 1,400 statements at 66–90%) |
| Everything outside the intelligence modules | 94% |
| `pipelines/` | 92% |
| `backend/app/` | 90% (88% after the merge) |
| Core modules raised by the audit | `reporting/render.py` 76 → 98%, `forecasting/run.py` 91 → 98%, `api/forecasts.py` 92 → 98%, `api/v1.py` 89 → 93%, `analytics/stats.py` 91 → 100% |
| Intelligence: `intelligence/expansion.py` 89%, `intelligence/school_districts.py` 82%, `pipelines/intelligence/` 79–90%, `api/expansion.py` 79%, `api/school_districts.py` 66% | The lowest are the disabled premium analysis (no route) and the power-analysis CLI |
| `pipelines/build.py` | 95% (including the school district hook) |
| Ingestion guards: `pipelines/common/` validation, observations, snapshot, manifest | 100% (validation was 85%, snapshot 94%) |
| Build orchestration, `pipelines/build.py` | 93% (was 80%) |
| ACS transform, `pipelines/census/acs.py` | 89% (was 85%) |
| HMDA county and national, IRS migration | 94–99% |

Tests now cover each failure path of these guards:

- `test_integrity_guards.py`: every quarantine reason, CRC corruption and tampered artifacts, writer rejections, duplicate keys, refused promotions, atomic-write cleanup.
- `test_acs.py`: malformed and duplicate rows, unparseable cells, zero denominators, a missing geography list.
- `test_snapshots.py`: a failed build leaves no partial directory, and the build CLI.

Uncovered lines that remain are mostly defensive branches for source layouts no current release uses. The lowest modules are the report renderer (76%; its HTML branches are covered by the browser journey) and `intelligence/power.py` (Antigravity's module, not changed here).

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
| 9 | Data-dir paths in view SQL | Built with f-strings from the operator's data directory. A quote in the path would break startup. Not reachable from requests. | Low; documented |
| 10 | Fair housing and privacy | Aggregates only. HMDA race, ethnicity and sex fields are never read. Signals are descriptive with no scores. The school spec excludes quality data and admission claims. Forecasts are labeled experimental. | OK |
| 12 | Core audit changes (2026-12-06) | The comparison overlap lookup binds its metro ids; the metric-ordered view name is fixed; `scripts/sweep.py` runs in-process with no network. No new route or mutation. | OK, tested |
| 11 | Intelligence modules (merged) | Routes use bound parameters, regex-checked or enum parameters, bounded `q`, `limit` and `trials`, and make no network calls. Expansion is behind a server-side research gate. The school premium study is disabled (steering risk). NCES enrollment parsers keep only totals and grade bands, never race, ethnicity or sex | OK, tested |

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
| Versions | `FORECAST_VERSION` 5 and `SEGMENTS_VERSION` 2. The ledger keeps every earlier version's files |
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

## MVP release readiness

**Engineering: ready for an owner-approved local MVP. Not releasable as approved: 0 of the required approvals are recorded.**

| Release check ([checklist](release-checklist.md)) | State |
|---|---|
| `validate.sh --audit` | Passes at `bf8b4e4` (2026-12-06) in 81 s. 214 backend tests; 22 unit tests; the real-data route sweep; 49 browser tests on real data with 1 skipped (performance, run by `benchmark.sh`); pip-audit and npm audit clean |
| Clean clone, full re-download | 2026-12-06 at `bf8b4e4`, empty uv and npm caches, new data directory: every source but BLS downloaded and validated (2.2 GB); build 152 s, forecasts and segments ran; `validate.sh --audit` passed every step except the one browser test that needs BLS data. BLS was refused because the keyless daily quota was already used that day; [installation.md](installation.md) now gives the two-step ingest for that case |
| Clean clone install | Passes in 114 s with empty caches (commit `95e35e9`) |
| Runtimes | Python 3.12 (pinned), 3.13 and 3.14 run 214 tests (2026-12-06). Node 22.22.2 (pinned) and 24.14.1 run typecheck, unit tests and the build |
| PRD performance targets | Met (2026-12-06). Pages under 250 ms cold, the county map 1.24 s (target 3 s), standard queries under 110 ms, the expansion event study about 0.5 s, serving memory 192 MB (target 4 GB) |
| Security review | Current (2026-12-06, row 12). The routes use bound parameters, regex-checked ids and bounded query sizes, and make no network calls. Parquet paths come from the operator's data directory (item 9) |
| Forecast labeling and horizon | Every forecast is labeled experimental. Property-value horizons are 1–3 quarters, at most about 7 months after the information date |
| Budget and scope | $0: public data only, no keys used, no paid services. Aggregate geographies only; HMDA protected fields are never read; no school ratings or premiums |
| Owner gates | All open: decision 0001 gates, P1–P6, the stack (0003). The application enforces the P1 gate itself and labels proposed policies as proposed |

**What an MVP release needs from the owner:** approve the release scope and sample markets (0001), the property-value forecast target, the stack (0003), and either approve or keep hidden the research modules (P1 D5, P2 D1–D2). Registering the BLS key (P4) is optional for an MVP.

## Open owner decisions

The one-page summary with recommendations is [owner-decisions.md](owner-decisions.md). Specific options and evidence for each blocked item are in [0004](decisions/0004-blocked-work-proposals.md). New since the last report: whether to accept the retrieval date as FHFA's availability date (owner item 9), since FHFA publishes no date the strict as-of rule can use.

- **Decision 0001 gates:** sample markets, hardware and budget, MVP split, credential registration, metric and display policies, and the workflow benchmark.
- **Credentials.** A free BLS API key unlocks BLS LAUS for every county and metro. The registration steps, which use an email address and an organization name, and the configuration are ready in [bls-api-key.md](bls-api-key.md). Nothing has been registered. BLS flat files would need a contact User-Agent; no personal contact is sent without approval.
- **Forecast targets.**
  - Approve or reject property-value change, which has retrospective evidence only.
  - Population growth at one year passes on 3 test origins (coverage 0.74 against 0.80) once base-change cases are reported separately. Two years and beyond lack test origins.
  - Real-time FHFA evaluation. Each daily refresh now stores every distinct FHFA release (content-addressed raw files), so a vintage archive accrues from 2026-12. Decide whether to evaluate on it once a year of vintages exists.
  - Decide whether to splice PEP across the 2010 and 2020 estimates bases.
- **Reliability display policy** (`configs/quality.yaml`, proposed). Rankings currently exclude CV above 30% by default.
- **Data scope.** National HMDA 2024 is built as proposed in P3. Confirm that scope, and whether to add earlier years. Crosswalk approvals.
- **Indices.** The PRD's buyer demand index is a weighted score. Signals are descriptive with no scores by policy, so publishing an index needs an owner decision on scoring.
- **Corporate expansion D1–D5** (P1):
  - Event source. The agent-compiled 76-event register needs analyst verification: only 4 events cite the specific release.
  - EDGAR contact header (not used).
  - Domestic scope (66 international and 10 domestic events are recorded).
  - Display of announced jobs and investment.
  - UI exposure. The API enforces research-only; `RE_RESEARCH_PREVIEW=1` is for local review only.
- **School districts D1–D3** (P2):
  - NCES and relationship-file sources. Pin the file URLs in `configs/catalog.yaml` and set `approved: true`.
  - Military and group-quarters flagging: add B26001; the flag then shows its 10% proposal.
  - Exclusion of school performance data.
  - **New:** the merged home-value "premium" study is disabled as outside the spec (steering risk). Enabling it would need an explicit owner and legal decision.
- **UI stack.** Next.js, TypeScript, Tailwind and MapLibre are implemented as a proposed choice ([0003](decisions/0003-frontend-stack.md)).

## Next stage

1. **Owner decisions P1–P6** in [0004](decisions/0004-blocked-work-proposals.md). Each lists the work that follows approval.
2. **Corporate expansion register review:** replace index-page evidence with the specific release for each event, or drop the event, before any D5 decision. The event study's power analysis needs about 40 verified international events for a 2% effect.
3. **Task 8:** score the forecast ledger as horizons mature. The first one-quarter FHFA horizons (target 2026Q4) mature when FHFA publishes that quarter in early 2027.
4. **Antigravity handoff:** apply the strict as-of rule to `power.load_panel` (see the core audit above).
5. **Owner action before release:** run [demo.md](demo.md) by hand (the PRD §27 journey) and record approvals; then merge approval for `main`.
