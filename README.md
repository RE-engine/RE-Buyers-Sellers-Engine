# RE-Buyers-Sellers-Engine

A local application for aggregate residential real estate demographic research, built on free public data from Census ACS and PEP, IRS SOI migration, FHFA HPI, HMDA and OMB/Census geography.

**It is not for** individual seller targeting, lending eligibility, underwriting or appraisal.

## Project baseline

- [Original PRD](docs/prd/Real_Estate_Demographic_Intelligence_PRD.md): supplied baseline, unchanged.
- [Baseline review](docs/reviews/2026-11-30-baseline-review.md) and [work plan](docs/superpowers/plans/2026-11-30-demographic-intelligence.md).
- Decisions: [0001 release scope](docs/decisions/0001-release-scope.md) (owner gates open), [0002 data infrastructure](docs/decisions/0002-data-infrastructure.md), [0003 frontend stack](docs/decisions/0003-frontend-stack.md) and [0004 proposals for the blocked work](docs/decisions/0004-blocked-work-proposals.md).
- [Architecture](docs/architecture.md): layers, data flow, the rules each layer enforces and the merged intelligence modules.
- [Progress and audit](docs/progress.md): status by milestone, benchmarks, real-data validation, security review and open owner decisions.
- [Outstanding owner decisions](docs/owner-decisions.md) and the [decision matrix](docs/owner-decision-matrix.md), the [release checklist](docs/release-checklist.md) and the [demonstration workflow](docs/demo.md).
- **Release candidate:** [release notes](docs/release-notes.md), [known limitations](docs/known-limitations.md), [user guide](docs/user-guide.md), [API quickstart](docs/api-quickstart.md) and the [technical handover](docs/handover.md).

## Quick start

Needs uv and Node 22.22.2 (`frontend/.nvmrc`). The full guide is [docs/installation.md](docs/installation.md).

```sh
uv sync --frozen && npm --prefix frontend ci     # Python 3.12 (.python-version) and frontend, from lockfiles
uv run python scripts/ingest.py                  # download, validate, promote a snapshot (~2.1 GB raw)
uv run python -m pipelines.build                 # processed Parquet for the current snapshot (~145 s first time, ~77 s cached; ~1.55 GB peak)
uv run python -m backend.app.forecasting.run     # walk-forward evaluation + experimental forecasts (~24 s)
uv run python -m backend.app.analytics.segments  # market segments and peers
bash scripts/dev.sh                              # UI + API on http://127.0.0.1:8000/ (API docs at /api/v1/docs)
bash scripts/validate.sh                         # lint, all tests, typecheck, build, the real-data route sweep and the browser journey
bash scripts/benchmark.sh                        # API latency, memory, page and map load times
```

**Configuration.** The environment variables are listed in [docs/installation.md](docs/installation.md#configuration). The server binds to loopback only by default.

**Data and snapshots.**
- Everything under `data/` is git-ignored.
- Raw downloads are content-addressed and immutable.
- A snapshot is promoted atomically only when every release in it validates.
- Each processed snapshot is written to `data/processed/<snapshot>/v<T>/`, where T is the transform version (now 5).
- Operating procedures are in [docs/operations.md](docs/operations.md) and the rules for values, uncertainty and comparability in [docs/methodology.md](docs/methodology.md).

## What exists

| Area | Where | Notes |
|---|---|---|
| Ingestion and snapshots | `scripts/ingest.py`, `pipelines/common/` | Conditional requests, hash and schema validation, quarantine, atomic incremental promotion, point-in-time availability |
| Geography | `pipelines/geography/` | Type + GEOID + vintage keys; OMB 2023 metros; series-break detection, including the Census list of code-preserving boundary changes; approval-gated crosswalks; local GeoJSON boundaries |
| Transforms | `pipelines/{census,irs,fhfa,hmda,bls}/`, `pipelines/build.py` | About 4.4M observations with MOE, quality flags, missing reasons and lineage. FHFA includes annual county indexes nationally. HMDA 2024 is nationwide (every county, state and metro) from the pinned One Year file. BLS LAUS covers every state plus sample markets without a key, and every county and metro with `BLS_API_KEY` ([setup](docs/bls-api-key.md)) |
| Refresh | `scripts/refresh.py`, `configs/refresh.yaml`, `POST /api/v1/data/refresh` | Ingest, build and forecast as one idempotent job with per-source minimum intervals; the endpoint is off unless `RE_ADMIN_TOKEN` is set. See [operations](docs/operations.md) |
| Read API | `backend/app/api/` | Search, profiles, observations, segmented series, comparisons, migration, signals, rankings, map values, coverage, CSV export, boundaries, snapshots and releases, forecasts and evaluations, mortgage scenarios, segments and peers, market reports, nationwide coverage diagnostics by source, geography type and boundary vintage (`/coverage/diagnostics`) |
| Web UI | `frontend/`, [decision 0003](docs/decisions/0003-frontend-stack.md) | Next.js static export served by the API. Covers profiles with peers, a MapLibre choropleth, comparisons, rankings, segments, forecasts, mortgage scenarios, and data dates and coverage. Printable market reports. No external tiles. Audited with axe (WCAG 2.1 A/AA) and at 320 px reflow. |
| Release checks | `scripts/{dev,validate,benchmark}.sh`, `.github/workflows/ci.yml` | Lockfile check, `ruff` lint, 414 backend tests (92% branch coverage on 2026-12-08), 61 frontend unit tests, typecheck and build on Python 3.12/3.14 and Node 22/24, Playwright journeys (91 browser tests) plus accessibility and reflow checks on real data, a 456-request real-data route sweep, dependency audits |
| Forecasting | `backend/app/forecasting/` | Property-value change at 1–3 quarters (under 12 months); population growth at 1–5 years. Point-in-time gated, with an immutable ledger for real-time scoring. See [evaluation](docs/research/model-evaluation.md). Experimental; not approved. |
| Segments and reports | `backend/app/analytics/segments.py`, `backend/app/reporting/`, specs: [segments](docs/specs/segmentation.md), [reports](docs/specs/reports.md) | Fixed-seed k-means with stability checks and an honest structure label; nearest peers; reproducible JSON and HTML reports |
| Corporate expansion | `backend/app/intelligence/expansion.py`, `backend/app/api/expansion.py`, `pipelines/intelligence/`, `/expansion/`, [spec](docs/specs/international-corporate-expansion.md), [module notes](docs/intelligence/corporate-expansion-progress.md) | Event contract and lifecycle, dedup pipeline, event study with placebo inference, power analysis, dashboard. **Research-only:** the API answers 403 until the owner decides D1–D5; set `RE_RESEARCH_PREVIEW=1` to review locally. The 87-event register has automated source checks only (0 analyst-confirmed); the analyst queue is `docs/research/expansion-review-queue.csv` |
| School districts | `backend/app/intelligence/school_districts.py`, `backend/app/api/school_districts.py`, `/school-districts/`, [spec](docs/specs/school-district-migration.md), [module notes](docs/intelligence/school-districts-progress.md) | ACS district profiles, rankings and detail with as-of; NCES crosswalk and enrollment parsers with an approval-gated catalog entry and build hook (P2 D1); institutional flag shown as not assessed until D2; no school quality or home-value premium output (spec, steering risk) |

## Proposed expansion: forward-looking housing demand intelligence

The engine will explore two additional research modules to identify potential housing demand catalysts and quantify their relationship with residential property values. These are proposed extensions, not implemented features.

Research-only first slices of both now exist (the *Corporate expansion* and *School districts* rows above). The scope below is the broader direction; anything beyond those rows is still proposed, and school outcome data and home-value premiums stay out of scope under the school-district [spec](docs/specs/school-district-migration.md) until owner decision D3.

### Corporate expansion and news intelligence

- Monitor public news, corporate announcements, government releases and economic development records for international corporate deals, foreign direct investment, headquarters relocations, manufacturing facilities and major expansions.
- Extract event location, announcement date, expected opening date, investment size, projected employment, compensation estimates, source reliability and project status where available.
- Geocode events and estimate potential changes in aggregate employment, migration, household formation, housing demand and supply constraints in affected markets.
- Use historical event studies and out-of-sample backtesting to evaluate whether announcements provide incremental predictive value for property appreciation over one-, three- and five-year horizons. Account for cancellations, delays, confounding market trends and information already reflected in prices.

### Educational demand and residential premium intelligence

- Analyze public school attendance boundaries, enrollment rules, academic indicators, available aggregated university admission outcomes, housing transactions and household migration to estimate school-related residential demand and price premiums.
- Compare otherwise similar properties across school boundaries and evaluate the incremental cost of access to competitive public high schools, including financing, taxes, transaction costs, resale value and alternative educational options.
- Explore whether the additional housing cost is economically justified relative to measurable educational opportunities. Where reliable data exists, report observed differences in selective university admission outcomes and the housing premium per percentage point of that observed difference.
- Distinguish association from causation: school-level admission statistics do not establish an individual student's probability of admission to Stanford or another selective university. Account for selection effects, socioeconomic confounders, academic competition, boundary changes and missing data. Do not fabricate admission probabilities.

### Research and validation requirements

Combine these signals with existing aggregate demographic and housing market research. Report uncertainty, source provenance, data coverage and historical validation results; avoid guaranteed price or educational outcomes. Prioritize free public data consistent with the current project baseline, and review data licensing, privacy and fair housing compliance before deployment. Outputs must remain aggregate market research rather than individual buyer targeting, housing steering, lending eligibility decisions or property underwriting.
