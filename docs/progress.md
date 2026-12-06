# Progress, benchmarks and audit

Updated 2026-12-05 on `alex/development`. Commits `9079119..2fbfaa2` and later are not pushed. All owner gates in decision 0001 are still open.

## Status by plan task

| Task | State | Done | Remaining |
|---|---|---|---|
| 1 Feasibility (M0) | ~90% | Source and coverage evidence; metric and forecast go/no-go | Owner approvals |
| 2 Ingestion and snapshots | 100% | Validated, atomic, incremental, point-in-time | — |
| 3 Geography | ~95% | Versioned keys, OMB 2023 metros, breaks, boundaries, approval-gated crosswalks | Census substantial-change list; no crosswalk approved |
| 4 ACS analytics | ~95% | 23 ACS metrics with MOE and reliability inputs; growth and demand pressure | Top-code constants to confirm against the technical docs |
| 5 HMDA and IRS | ~90% | IRS national, HMDA aggregates for 7 sample counties and their metros | National HMDA extraction (size and budget decision) |
| 6 Read API | ~95% | 18 routes, OpenAPI, contract tests, CSV export | Frontend types (Task 7) |
| 7 UI | 0% | — | All |
| 8 Forecasting | ~80% | Baselines, ridge, walk-forward, intervals, evaluation, API | Household growth blocked; UI |
| 9 Coverage and refresh | ~25% | PEP and FHFA adapters; national coverage for ACS, PEP, IRS and FHFA | BLS adapter, refresh jobs and admin endpoint |
| 10 P1 analytics | ~20% | MOE-tested change detection, peer ranks, rankings, international-migration context | Indices, clustering, scenarios, reports |
| 11 Release validation | ~20% | Benchmark script, security review below | CI, `validate.sh`, end-to-end install test, docs |
| Corporate expansion module | ~35% | Contracts, lifecycle, mapping, event-study harness ([spec](specs/international-corporate-expansion.md)) | Approved event source, ingestion, routes |
| School district module | ~40% | ACS district profiles, rankings, comparisons ([spec](specs/school-district-migration.md)) | Boundary-change files, enrollment, rollups |

**Overall: about 60%** of the planned engineering scope, as the unweighted mean of the 13 rows. It is 0% of the required owner approvals.

The M1–M3 backends are functional. They lack the UI (Task 7) and release validation (Task 11), so no milestone's exit evidence is complete.

## Data (snapshot `snap-c36549462c1d240c`)

The snapshot holds about 1.6 GB of raw data, which builds to 26 MB of Parquet.

| Source | Observations |
|---|---|
| ACS 1-year 2018–2025 (2018 and 2019 are prototype releases; no 2020) and 5-year 2015–2019 (prototype) and 2020–2024 | 2.02M |
| PEP vintages 2011–2025 | 1.77M |
| IRS county and state migration, 2018–19 through 2022–23 | 281k |
| FHFA HPI | 92k |
| HMDA | 760 |

**Geography coverage.**
- Nation, 52 states, about 3,220 counties and 393 metros (OMB 2023).
- School districts from ACS: about 10,900 unified, 1,980 elementary and 500 secondary.

Reconciliations are recorded in [0002](decisions/0002-data-infrastructure.md). Examples:
- Travis County IRS 2021–22 net is −9,351.
- PEP metros match the published CBSA estimates for 387 of 387.

## Benchmarks

Measured on an Apple M2 (8 GB) running macOS 26.2, Python 3.14 (a uv-selected interpreter that satisfies `>=3.12`), against the snapshot above.

| Step | Wall time | Peak RSS | Target |
|---|---|---|---|
| Build processed snapshot | ~69 s | ~1.35 GB | bulk processing, < 4 GB |
| Forecast run (3 targets, 407k cases) | 15.8 s | 1.58 GB | — |
| API cold start | 172 ms | — | — |

**API latency, one client.** Warm, 20 runs per route, from `scripts/benchmark.py`.

| Route | p50 | p95 |
|---|---|---|
| health | 3 ms | 3 ms |
| profile | 14 ms | 14 ms |
| compare (3 metros) | 18 ms | 18 ms |
| migration | 26 ms | 27 ms |
| signals | 94 ms | 102 ms |
| rankings | 30 ms | 31 ms |
| forecasts | 6 ms | 9 ms |
| CSV export | 23 ms | 24 ms |
| county boundaries (1.5 MB) | 6 ms | 6 ms |

Peak RSS for the in-process server is 242 MB.

**Concurrency.** Mixed routes against a uvicorn server on loopback, 2 DuckDB threads per connection.

| Clients | Throughput | p50 | p95 | Max |
|---|---|---|---|---|
| 1 | 28 req/s | 17 ms | 102 ms | — |
| 4 | 64 req/s | 29 ms | 280 ms | — |
| 16 | 93 req/s | 87 ms | 493 ms | 812 ms |

Before the DuckDB thread cap, the 16-client p95 was 1.33 s.

## Security and privacy review

| # | Area | Finding | Status |
|---|---|---|---|
| 1 | SQL injection | All user values are bound parameters. Interpolated SQL fragments come from fixed strings or `Literal` enums. | OK |
| 2 | Path traversal | Snapshot ids are regex-checked and must be listed. Boundary types are an enum. File paths never come from requests. | OK |
| 3 | CSV formula injection | Text cells starting with `= + - @ \t \r` are prefixed with `'`. | OK, tested |
| 4 | Network exposure | Loopback bind by default. Non-loopback Host headers are rejected (DNS rebinding). No CORS. No mutation routes. | Fixed this session, tested |
| 5 | Error disclosure | Unexpected errors return an opaque `internal_error`. Job errors redact key and token query parameters. | Fixed this session, tested |
| 6 | Resource limits | Bounded `limit` values, required filters, a 100k-row export cap, and a DuckDB memory limit and thread cap. No rate limiting. | Accepted for single-user local use |
| 7 | Secrets | No credentials in the repo. `.env` is ignored. The Census key is unused because bulk files are used instead. | OK |
| 8 | Dependency vulnerabilities | **Not scanned.** The automated `pip-audit` call was denied in this session. | Open: run `uvx pip-audit` |
| 9 | Data-dir paths in view SQL | Built with f-strings from the operator's data directory. A quote in the path would break startup. Not reachable from requests. | Low; documented |
| 10 | Fair housing and privacy | Aggregates only. HMDA race, ethnicity and sex fields are never read. Signals are descriptive with no scores. The school spec excludes quality data and admission claims. Forecasts are labeled experimental. | OK |

## Open owner decisions

- **Decision 0001 gates:** sample markets, hardware and budget, MVP split, credential registration, metric and display policies, and the workflow benchmark.
- **Forecast targets.**
  - Approve or reject property-value change, which has retrospective evidence only.
  - Approve or reject population growth, whose intervals under-cover and whose test windows are thin.
  - Decide whether to start archiving FHFA releases for a real-time evaluation.
  - Decide whether to splice PEP across the 2010 and 2020 estimates bases.
- **Reliability display policy** (`configs/quality.yaml`, proposed). Rankings currently exclude CV above 30% by default.
- **Data scope.** National HMDA extraction. Crosswalk approvals.
- **Corporate expansion D1–D5:** event source, EDGAR contact header, domestic scope, display of announced jobs, and UI exposure.
- **School districts D1–D3:** NCES and relationship-file sources, military and group-quarters flagging, and exclusion of school performance data.
- **UI stack** for Task 7. The plan proposes React with Vite and Playwright.

## Next stage

1. **Task 7 UI:** profiles, map, comparisons and forecast display, with "Unavailable" distinct from 0.
2. **Task 11:** CI, `scripts/validate.sh`, an end-to-end install test and a dependency audit.
3. **Task 9:** BLS adapter and a refresh job.
4. **After owner decisions:** an FHFA vintage archive, school district relationship files and an expansion event source.
