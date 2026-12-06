# Demographic Intelligence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver a reproducible, standalone local research application that explains aggregate buyer, homeowner, migration and household trends using free public data.

**Architecture:** A single local ingestion worker writes immutable raw artifacts and validated Parquet snapshots; DuckDB serves aggregate analytics and SQLite stores jobs/settings. FastAPI exposes versioned contracts to a React client. Historical availability, geography vintages, quality and provenance travel with every metric and forecast.

**Tech Stack:** Python 3.12, FastAPI, Pydantic, HTTPX, Polars, PyArrow, DuckDB, SQLite, Pytest; React, TypeScript, Vite, Tailwind CSS, Leaflet, Plotly.js, Vitest, Playwright. Introduce Statsmodels/scikit-learn with forecasting; other PRD libraries only when a measured need appears. Exact versions and lockfiles are an implementation deliverable.

**Spec:** [Original PRD](../../prd/Real_Estate_Demographic_Intelligence_PRD.md), with [review and proposed clarifications](../../reviews/2026-11-30-baseline-review.md).

**Status:** Proposed work plan, 2026-11-30. The user designated the PRD as the baseline; implementation choices and scope resolutions below are recommendations, not recorded approvals. No product code or source-access validation exists yet. Commands and file paths below describe future implementation, not checks already run.

## Global constraints

- “Additional development budget: $0”; no paid APIs/datasets, proprietary data, internal company access or mandatory cloud hosting. Existing hardware, storage, electricity, internet and labor are excluded from this budget.
- “Standalone local web application”; Python 3.12; `/api/v1` prefix; default loopback binding.
- “Never silently replace missing data with zero.” Keep observed, survey, derived, forecast and unavailable values distinguishable.
- “ZIP codes and ZCTAs are not interchangeable.” P0 geography: nation, state, metro, county; tract/place P1; ZCTA/block group P2.
- No individual seller propensity, reidentification, protected-class targeting, underwriting or lending-eligibility decisions. Honor source disclosure restrictions and approved reliability policy.
- Performance targets: “cached dashboard <2 seconds; standard query <1 second; map <3 seconds; cached forecast <1 second; report <15 seconds; normal memory <4 GB.” Measure with recorded hardware, sample sizes, cache state and concurrency.
- Models require historical availability, chronological backtests, baseline comparison and uncertainty. “target 10% MAE improvement where achievable” is not a promised result.
- Raw artifacts immutable; source/release/method attribution reproducible; synthetic fixtures explicitly labeled. Never commit downloads, credentials, databases or model binaries to Git.
- Cloud tasks already have isolated checkouts. Use the existing checkout; do not create a worktree unless requested. Future onboarding scripts must preserve this rule.

## Review focus

1. Revised or delayed data must not leak into earlier forecasts — tests in Tasks 2 and 8.
2. Boundary changes and county/metro identifier collisions must not corrupt joins or totals — Task 3.
3. Suppressed values, actual zeroes, zero denominators and unaggregatable medians must remain distinct — Tasks 4–6.
4. Interrupted downloads, schema drift and offline startup must preserve the last valid snapshot — Tasks 2 and 11.
5. Unsupported queries, local mutation endpoints and missing UI data must fail clearly and safely — Tasks 6, 7 and 11.

## Release milestones and dependencies

| Milestone | Tasks / dependencies | Exit evidence |
|---|---|---|
| M0: feasibility | 1 | Official-source retrieval evidence, coverage matrix and approved definitions for the first slice |
| M1: end-to-end descriptive slice | 2 → 3 → 4 → 6 → 7 | Real ACS data reaches local profile/map/comparison with provenance |
| M2: descriptive MVP | 5 after 3–4, then extend 6–7 | ACS/HMDA/IRS buyer, mobility and migration journeys; CSV; declared coverage |
| M3: forecast-capable MVP | 8 after 4–6, then forecast views in 7 | Household/population baselines, honest uncertainty, backtests and reproducible artifacts |
| M4: complete P0 / release candidate | 9 and 11, plus 1–8 acceptance | Nation/state/county/eligible-metro coverage, required metrics and measured release checks |
| M5: broader v1 / P1 | 10 and remaining 9–11 work | Indices, segmentation, scenarios, reports and additional approved forecast targets |

M1/M2 are useful intermediate releases, not the full PRD definition of done. Household and population forecasts remain required for complete P0. Purchase forecasts remain conditional on feasibility for the MVP and P1 in the broader roadmap. The original 10–12-week estimate is provisional; estimate effort after M0 using measured download/processing costs and available engineering time. Do not use calendar estimates as acceptance criteria.

## Proposed file structure and shared contracts

Use the repository root as the application root, without an extra nested project directory:

- `backend/app/main.py`, `api/`, `schemas/`: HTTP boundary and shared typed responses.
- `backend/app/services/`: snapshot queries and local jobs; `analytics/`: pure metric definitions; `forecasting/`, `segmentation/`, `reporting/`: separately testable capabilities.
- `pipelines/common/`, `census/`, `hmda/`, `irs/`, `bls/`, `fhfa/`: source adapters, immutable storage and transformations.
- `frontend/src/{pages,components,charts,maps,services,types}/`: feature UI, generated API types and accessible visuals.
- `configs/metrics.yaml`, `configs/sources.yaml`, `configs/quality.yaml`: versioned definitions and source/reliability policy.
- `backend/tests/`, `frontend/tests/`, `tests/fixtures/`: unit/integration/UI fixtures; live-source checks opt-in.
- `data/{raw,processed,features,geographic,metadata}/`, `models/artifacts/`, `reports/`: ignored local outputs.
- `pyproject.toml`, `uv.lock`, `frontend/package.json`, `frontend/package-lock.json`, `.env.example`, `.gitignore`, `scripts/`, `.github/workflows/ci.yml`: reproducible installation, execution and checks.

Define shared Pydantic contracts in `backend/app/schemas/data.py` and `schemas/jobs.py` before consumers:

- `GeographyKey`: `id: str`, `type: Literal[nation,state,county,metro,tract,place,zcta,block_group]`, `vintage: str`.
- `ReleaseManifest`: `source_id`, `release_id`, `source_url`, `sha256`, `retrieved_at`, nullable `published_at`, `availability_status`, `schema_version`, `artifact_path`, `terms_url`.
- `Observation`: `geography: GeographyKey`, `metric_code`, `period_start`, `period_end`, nullable `value`, `unit`, nullable `margin_of_error`, `source_id`, `release_id`, nullable `published_at`, `retrieved_at`, `observation_type`, `quality_flags: list[str]`, nullable `missing_reason`.
- `QueryContext`: required `snapshot_id`, optional `available_as_of: date`; unknown publication dates cannot satisfy a historical cutoff without documented evidence.
- `Job`: `id`, `kind`, `status` (queued/running/succeeded/failed), timestamps, sanitized error, input/output snapshot IDs.
- `ForecastRecord` in `schemas/forecasts.py`: geography, target/units/horizon, origin/target period, point and interval/level/method, model/version, training period/snapshot, evaluation ID and validation status.

A database migration/schema task must encode uniqueness for geography + period + metric + source + release (and any survey universe dimensions discovered in M0). Public source URLs must not contain keys. API responses also carry snapshot ID, coverage and quality metadata; no bare numeric score without context.

## Task 1: Establish source and metric feasibility

**Files:** Create `docs/research/source-inventory.md`, `docs/research/coverage.csv`, `docs/research/feasibility.md`, `docs/decisions/0001-release-scope.md`, `configs/sources.yaml`, `configs/metrics.yaml`, `configs/quality.yaml`.

**Interfaces:** Produces verified source specifications and metric definitions consumed by Tasks 2–5. Each metric specifies source variables, universe, units, aggregation, geography, period, availability and suppression policy.

- [ ] Inspect official documentation and make one bounded read-only retrieval for ACS, HMDA and IRS using existing access. Record URL, release, HTTP outcome, file/schema sample, terms, size and publication evidence; inspect credential presence without printing values.
- [ ] Inventory all 15 sources listed in PRD §6; mark verified, unverified, unavailable and optional distinctly. For unavailable APIs investigate documented bulk alternatives; never imply success from documentation alone.
- [ ] Select sample markets/years based on joint coverage, with at least a state, county and metro case plus a documented missing-coverage case. Record proposed national expansion and target hardware/disk limits.
- [ ] Define purchase originations, affordability, mobility, household growth, migration denominators and survey universes; resolve the review's scope contradictions explicitly. Record source-specific suppression/reliability rules before displaying affected data.
- [ ] Publish a go/no-go table for each requested metric and forecast target. Stop a dependent feature when the required label/geography/history is unavailable, and continue independent work.

**Acceptance:** Another developer can retrieve the selected real releases and explain each metric's coverage, units and caveats. This is an evidence/documentation task; no artificial unit tests required. Commit the source inventory and definitions when reviewed.

## Task 2: Reproducible ingestion and snapshot lifecycle

**Files:** Create `pyproject.toml`, `uv.lock`, `.gitignore`, `.env.example`, `pipelines/common/{download,manifest,validation,snapshot}.py`, `backend/app/schemas/{data,jobs}.py`, `backend/app/services/jobs.py`, `backend/tests/test_ingestion.py`, `scripts/ingest.py`.

**Interfaces:** `fetch_release(spec: SourceSpec) -> ReleaseManifest`; `validate_release(manifest: ReleaseManifest) -> ValidationReport`; `promote_snapshot(manifests: list[ReleaseManifest]) -> str`. Define `SourceSpec`/`ValidationReport` in `pipelines/common/manifest.py`. Failed validation cannot promote a snapshot.

- [x] Write tests `test_repeat_ingest_preserves_hash`, `test_interrupted_download_never_promotes`, `test_schema_drift_quarantines`, `test_unknown_publication_excluded_as_of`, and `test_last_valid_snapshot_survives_failure`; assert no partial artifact becomes current and originals are unchanged.
- [x] Run `uv run pytest backend/tests/test_ingestion.py -q`; confirm failures originate from missing behavior.
- [x] Implement verified HTTPS downloads, bounded retries/timeouts, temporary files, content hashes, release manifests, validation logs and atomic promotion. Keep one writer; persist run/job state in SQLite. Install using a locked environment.
- [x] Rerun the same tests, then ingest the selected real sample twice; demonstrate identical release identity and no duplicate observations. Record logs and disk/memory cost.
- [x] Commit code, lockfile and tests; exclude generated data and secrets.

## Task 3: Versioned geography and local boundaries

**Files:** Create `pipelines/census/geography.py`, `backend/app/geospatial/crosswalks.py`, `backend/tests/test_geography.py`, `configs/geographies.yaml`.

**Interfaces:** `resolve_geography(id: str, kind: str, vintage: str) -> GeographyKey`; `aggregate_observations(rows: list[Observation], target: GeographyKey, metric_code: str) -> Observation`. Unsupported aggregations raise a typed error instead of fabricating values.

- [x] Write cases for leading zero preservation, county/metro ID collision, boundary vintage change, unmatched geography, and totals before/after permitted aggregation. Assert component medians cannot be averaged into a metro median.
- [ ] Run `uv run pytest backend/tests/test_geography.py -q` and confirm expected failures. *(2026-12-05: tests were written with the implementation; a failure-first run was not recorded.)*
- [x] Implement explicit GEOID/type/vintage keys, versioned metro memberships and metric-aware aggregation. Retrieve and simplify official boundaries locally with recorded attribution; compute rates from component numerators/denominators.
- [x] Rerun tests and verify the selected markets against official names and counts. Record coverage and unmatched rows; reject lossy joins unless explicitly documented and approved.
- [x] Commit geography adapter, policies and fixtures, excluding downloaded boundaries.

## Task 4: ACS household, housing and homeowner analytics

**Files:** Create `pipelines/census/acs.py`, `backend/app/analytics/{households,mobility,affordability}.py`, `backend/tests/test_acs.py`, `backend/tests/test_metrics.py`.

**Interfaces:** `transform_acs(manifest: ReleaseManifest) -> list[Observation]`; `growth_rate(current: float | None, previous: float | None) -> float | None`; `demand_pressure(household_growth: float | None, unit_growth: float | None) -> float | None`.

- [x] Write tests asserting growth from 100 to 110 is 10%, zero/missing denominator is unavailable, 3% household minus 1% unit growth is 2 percentage points, and suppression stays distinct from a true zero. Verify ACS 1-year and 5-year observations cannot collide and MOE/universe metadata survives transformation.
- [ ] Run `uv run pytest backend/tests/test_acs.py backend/tests/test_metrics.py -q`; confirm intended failures. *(2026-12-05: tests were written with the implementation; a failure-first run was not recorded.)*
- [x] Implement selected household/population/housing/tenure/homeownership/mobility observations and source-supported affordability measures. Do not claim net household change directly measures gross household formation or pressure proves a shortage.
- [x] Rerun tests; reconcile selected real metrics to source values and retain quality reports in snapshot metadata.
- [x] Commit source adapter, analytics and tests.

## Task 5: Mortgage activity and IRS migration

**Files:** Create `pipelines/hmda/ingest.py`, `pipelines/irs/ingest.py`, `backend/app/analytics/{buyers,migration}.py`, `backend/tests/{test_hmda,test_irs}.py`.

**Interfaces:** `transform_hmda(manifest: ReleaseManifest) -> list[Observation]`; `transform_irs(manifest: ReleaseManifest) -> list[Observation]`; `net_migration(inflows: float | None, outflows: float | None) -> float | None`. Store source flow records separately with origin/destination geography and denominator definitions.

- [x] Write fixture tests for release-specific HMDA units/categories and purchase-originated versus refinance/denial filtering. Assert no cash-buyer coverage claim and no public record-level response. For IRS assert inflows 120 minus outflows 80 equals 40, null stays null, suppression remains labeled, and population-rate computation is blocked for incompatible denominators/periods.
- [ ] Run `uv run pytest backend/tests/test_hmda.py backend/tests/test_irs.py -q`; verify expected failures. *(2026-12-05: tests were written with the implementation; a failure-first run was not recorded.)*
- [x] Implement incremental/chunked processing and aggregate outputs. Document HMDA income universe, reported age categories and survey versus mortgage-derived characteristics. Add homeowner/migration profiles only for supported geography/time combinations.
- [x] Rerun tests and reconcile real sample aggregates to official source totals or documented filters; record exclusions rather than forcing equality between different universes.
- [x] Commit adapters/tests and update coverage evidence.

## Task 6: Read API and reproducible CSV exports

**Files:** Create `backend/app/main.py`, `backend/app/api/{markets,sources,health,jobs}.py`, `backend/app/services/queries.py`, `backend/app/schemas/api.py`, `backend/tests/test_api.py`.

**Interfaces:** `query_market(geography: GeographyKey, context: QueryContext) -> MarketProfile` (defined in `schemas/api.py`); `/api/v1/geographies`, `/markets/{id}/profile`, `/demographics`, `/buyers`, `/mobility`, `/migration`, `/housing`, `/markets/compare`, `/markets/rankings`, `/sources`, `/health`. Subresource paths use the full market prefix. Add `GET /jobs/{id}` for asynchronous operations.

- [x] Write API tests for known/unknown market, explicit unsupported metric, invalid period, pagination, fixed-route precedence and three-market comparison using a common release policy. Assert attribution, quality and snapshot ID on all metric responses; invalid inputs produce documented 4xx responses.
- [ ] Run `uv run pytest backend/tests/test_api.py -q`; confirm intended failures. *(2026-12-05: tests were written with the implementation; a failure-first run was not recorded.)*
- [x] Implement parameterized DuckDB reads, bounded queries, version-aware caches, OpenAPI schemas, explicit error shapes and CSV exports with units/source/release/coverage fields. Protect CSV text cells from spreadsheet formula execution.
- [x] Rerun tests and make real local requests against the promoted sample snapshot. Check `/health` distinguishes service liveness from absent/invalid data and ensure displayed comparisons cannot silently mix incompatible releases.
- [x] Commit API and contract tests. Generate frontend types from OpenAPI in the UI task.

## Task 7: Usable descriptive UI, maps and comparisons

**Files:** Create `frontend/package.json`, `frontend/package-lock.json`, `frontend/src/pages/{Overview,Explorer,Comparison,DataModels}.tsx`, `frontend/src/components/{MetricCard,QualityNotice}.tsx`, `frontend/src/maps/MarketMap.tsx`, `frontend/src/services/api.ts`, `frontend/src/types/api.ts`, `frontend/tests/{metrics.test.tsx,journey.spec.ts}`.

**Interfaces:** Uses Task 6 OpenAPI types. Selected geography, period and snapshot are shared across profile, map, charts and export; unsupported layers remain labeled unavailable.

- [ ] Write component tests asserting null displays “Unavailable” while zero displays 0, warnings/sources remain visible, and period changes do not leave stale comparison values. Write a Playwright journey selecting a market, inspecting trends, comparing three markets and exporting source-attributed CSV.
- [ ] Run `npm --prefix frontend test -- --run` and `npm --prefix frontend run test:e2e`; confirm expected failures with documented backend/fixture setup.
- [ ] Implement profile tabs for buyers, homeowners, migration and housing; local polygon choropleths, legends, period filters, accessible tables and keyboard navigation. Use no external map tile dependency. Show data dates and mortgage coverage prominently.
- [ ] Rerun UI tests, `npm --prefix frontend run build`, and the journey against the real sample backend. Verify offline cached viewing and measured dashboard/map latency; inspect contrast and non-color cues.
- [ ] Commit UI/lockfile/tests. Extend this same journey with forecast display after Task 8 rather than shipping an empty forecast page.

## Task 8: Household/population baselines and honest backtests

**Files:** Create `backend/app/forecasting/{baselines,backtest,intervals,registry}.py`, `backend/app/schemas/forecasts.py`, `backend/app/api/models.py`, `backend/tests/test_forecasting.py`, `frontend/src/pages/Forecasts.tsx`, `docs/research/model-evaluation.md`.

**Interfaces:** `forecast_baseline(history: list[Observation], horizon_years: int, context: QueryContext) -> list[ForecastRecord]`; `evaluate_walk_forward(target: str, snapshot_id: str) -> EvaluationReport`, defined in `schemas/forecasts.py`. Serve `/markets/{id}/forecasts`, `/models`, `/models/{id}/evaluation`.

- [x] Write tests where future/revised releases cannot alter a historical fold, preprocessors fit only training data, naive forecasts repeat the last value, and requested annual horizons 1–5 remain explicit. Assert intervals are ordered, target units preserved, and zero-denominator WAPE/MASE is undefined with a reason rather than infinity or zero.
- [ ] Run `uv run pytest backend/tests/test_forecasting.py -q`; confirm intended failures. *(2026-12-05: tests were written with the implementation; a failure-first run was not recorded.)*
- [x] Implement naive and historical-growth baselines, walk-forward evaluation and residual-based intervals assessed out of sample. Record MAE/RMSE/MASE/WAPE, directional/rank metrics where meaningful, interval coverage, fold dates and geographic slices. Handle insufficient history as an explicit unavailable forecast.
- [x] Rerun tests and evaluate real household/population histories with known release availability. Publish evaluation evidence, training snapshot, baseline comparison and limitations. Use a simple validated baseline when stronger models add no value; do not substitute fabricated results for failed validation. *(Population only. Household growth is not evaluated; see docs/research/model-evaluation.md. Property-value change at 1–3 quarters was added as requested on 2026-12-05.)*
- [ ] Add forecast chart, uncertainty and model details to the UI journey. Commit tests, implementation and evaluation document, excluding model artifacts. Any purchase/migration forecast gets its own target-specific extension and gate. *(Code, tests and the evaluation document are committed; the UI part waits on Task 7.)*

## Task 9: Expand economic context, coverage and refresh operations

**Files:** Create `pipelines/{bls,fhfa}/ingest.py`, `pipelines/census/population.py`, `backend/app/services/refresh.py`, `backend/app/api/admin.py`, `backend/tests/test_refresh.py`, `docs/research/coverage-report.md`.

**Interfaces:** Adapters reuse `ReleaseManifest`/`Observation`; `enqueue_refresh(source_ids: list[str]) -> Job`; authorized `POST /api/v1/data/refresh` returns 202 with job ID, consumed through Task 6 job endpoint.

- [ ] Extend source-specific tests before implementation for BLS employment, FHFA prices and Population Estimates, including corrections and inconsistent periods. Add refresh tests for missing authorization, duplicate jobs and unavailable source; all must leave the current snapshot intact on failure.
- [ ] Run `uv run pytest backend/tests/test_refresh.py -q` plus new adapter suites; confirm expected failures, then implement adapters and local single-worker scheduling with explicit refresh policy and no duplicate scheduler startup.
- [ ] Rerun suites, perform a bounded real refresh and demonstrate restart recovery/idempotency. Request only necessary missing free keys/network destinations through environment settings after verifying actual access.
- [ ] Expand to nation/state/counties/all supported metros, publish denominator and exclusion reasons, and assess six-source coverage under the agreed source-count definition. Validate memory/runtime on the declared hardware.
- [ ] Commit operational code and coverage evidence. FRED/ALFRED, HUD, BEA, permits, Decennial, PUMS, AHS and CPS remain separately scoped additions driven by missing metric needs, not automatic dependencies.

## Task 10: P1 analytics, segmentation, scenarios and reporting

This is a follow-on program, not one implementation commit. Write a focused subsystem plan for each row before coding; each must define source contracts, concrete tests and independent acceptance. Keep these out of the P0 critical path except forecast visualization and CSV already covered above.

| Work package / proposed files | Scope and acceptance |
|---|---|
| Indices: `backend/app/analytics/indices.py`, `backend/tests/test_indices.py` | Version BDI weights 30/20/15/15/10/10% from PRD as experimental; explicitly define normalization/direction/reference universe and missingness. Test weights sum to 1, missing components do not silently reweight, and outputs reproduce. Mobility index must not claim turnover without observed labels. Serve `/indices`. |
| Change detection: `analytics/changes.py`, `tests/test_changes.py` | Define meaningful change with sampling uncertainty and multiple comparisons; test known change/no-change fixtures, not just percent deltas. Add migration flow visuals and income changes only with consistent definitions. |
| Segmentation: `segmentation/clusters.py`, `tests/test_clusters.py` | Fit a small interpretable baseline, test fixed-seed reproducibility and stability across resamples/periods, evaluate silhouette/Davies-Bouldin. Publish features and caveats; serve `/segments`. Add GMM/HDBSCAN/PCA/UMAP only when justified. |
| Additional forecasts: `forecasting/targets.py`, `tests/test_forecast_targets.py` | Purchase 1–2 years; migration, affordability, mobility 1–3; demand pressure 1–5. Compare Ridge/ETS and then tree/boosting alternatives against the same folds; explanations describe model behavior. Conditional turnover stays blocked without labels; homeownership is P2. |
| Scenarios: `analytics/scenarios.py`, `tests/test_scenarios.py` | Pure mortgage payment and burden first, with zero-rate result L/360, invalid input handling and explicit excluded costs. `/scenarios` must distinguish arithmetic sensitivity from empirically validated forecasts; no causal claims from association. |
| Reports: `reporting/render.py`, `api/reports.py`, `tests/test_reports.py` | `/reports` queues a local job; PDF/HTML/JSON/Parquet plus CSV preserve sources, units, date, uncertainty and methodology. Test output content against query values, safe output paths and deterministic narrative templates; benchmark report <15 seconds. |
| P1 geography and UI | Tract/place support only after coverage/reliability tests. Add reports/scenarios/segmentation pages, saved settings only in P2. Retain full offline/local operation. |

Mortgage lock-in analysis requires a separate feasibility decision on outstanding mortgage data. Future regime detection, long-term simulation, local research assistant and enterprise integration (PRD §24–25) are deferred; each needs a new spec and does not enter this release by implication.

## Task 11: Release validation and local installation

**Files:** Create `scripts/{dev,validate,benchmark}.sh`, `.github/workflows/ci.yml`, `backend/tests/test_end_to_end.py`, `docs/{installation,operations,methodology,release-checklist}.md`; update `README.md`.

**Interfaces:** Document `uv sync --frozen`, `npm --prefix frontend ci`, `bash scripts/dev.sh` and `bash scripts/validate.sh`. Development startup launches the local API/UI and checks readiness; validation orchestrates backend/UI/build/e2e suites and preserves failure exit codes.

- [ ] Add an end-to-end fixture test from ingestion through comparison/export, plus corrupted artifact, source outage, interrupted refresh, stale cache, rejected admin request and fresh local startup cases. Avoid committing real microdata or secrets.
- [ ] Run the end-to-end cases before implementing orchestration and verify intended failures; implement scripts, documented paths/ports and CI with deterministic fixture tests plus separately labeled optional live checks.
- [ ] Run `bash scripts/validate.sh`; confirm meaningful test counts, build success and correct failure propagation. Measure the PRD targets using `bash scripts/benchmark.sh` on declared data/hardware; distinguish normal serving memory from bulk processing/training peaks.
- [ ] Perform a clean local install, retrieve real public data and complete the PRD §27 journey: select supported market, view buyer/homeowner characteristics and trends, compare markets, inspect validated forecasts and export evidence. Record exact commands, versions and results.
- [ ] Review input validation, parameterized queries, local-only binding, admin authorization, restrictive CORS/origin policy, dependency scan results, attribution and disclosure controls. Define critical pipeline modules and verify at least 80% coverage with the agreed measure; document all endpoints and resolve critical security findings.
- [ ] Save tested cloud installation/startup instructions when real scripts exist; live processes must restart in future tasks. Commit release documentation and code only after checks pass. Publication/deployment is separate from this work plan.

## Requirement traceability

| Baseline requirements | Planned location |
|---|---|
| DATA-001–008, DATA-013 | Tasks 1–4; source expansion in 5 and 9 |
| DATA-009–012 | Reliability in 2; operational refresh and quality reports in 9 |
| BUY-001–005 | Tasks 4–7 |
| BUY-006–010 | Task 10 (indices, detection, target forecasts, scenarios, reports) |
| SEL-001–004, SEL-008 | Tasks 4–7, with observed-versus-proxy labels |
| SEL-005–007, SEL-009 | Task 10; lock-in/turnover gated by source feasibility |
| MIG-001–002, MIG-004–005 | Tasks 4–7 |
| MIG-003, MIG-006–008 | Task 10 |
| UI-001–009, UI-015–016 | Tasks 6–7; national/market coverage completed in 9 |
| UI-010–012 | Task 8 (advanced explanations expanded in 10) |
| UI-013–014 | Task 10 |
| UI-017 | P2 backlog |
| Household/population P0 forecasts; §12 validation | Task 8, acceptance in 11 |
| §10 segmentation; remaining §11 targets | Task 10; homeownership P2, turnover conditional |
| §14–16 architecture/storage/API | Tasks 2–3, 6, 8–10 |
| §17/20 performance, resilience, accessibility, testing | Per-task tests plus 7 and 11 |
| §19 MVP checklist; §21 success; §26–27 deliverables/done | Milestones M2–M5 and Task 11; no claim of full completion at M1 |
| §24–25 future features/integrations | Deferred; separate scope after baseline delivery |

## Execution and decision gates

Start with Task 1. Review the source evidence, metric definitions, hardware budget and proposed milestone split before dependent product implementation. For each code task, write the specified behavior tests, observe the expected failure, implement, verify, inspect the diff and commit a coherent deliverable. Do not batch all modeling and all UI work into unreviewable changes.

Owner choices listed in the baseline review remain open; no unanswered preference is represented here as approval. Before execution, confirm the architecture/scope recommendations and choose inline or delegated implementation. This documentation task authorizes neither product implementation nor publication.
