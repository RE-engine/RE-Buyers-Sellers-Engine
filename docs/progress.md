# Progress, benchmarks and audit

Updated 2026-12-05 on `alex/development`. Nothing is pushed; every commit on this branch, up to the latest, is local only. All owner gates in decision 0001 are still open.

## Status by plan task

| Task | State | Done | Remaining |
|---|---|---|---|
| 1 Feasibility (M0) | ~90% | Source and coverage evidence; metric and forecast go/no-go | Owner approvals |
| 2 Ingestion and snapshots | 100% | Validated, atomic, incremental, point-in-time; POST sources with env-only keys | — |
| 3 Geography | ~98% | Versioned keys, OMB 2023 metros, code-change breaks plus the Census list of code-preserving boundary changes (`configs/geography_changes.yaml`), boundaries, approval-gated crosswalks; the profile warns about changes | No crosswalk approved |
| 4 ACS analytics | 100% | 23 ACS metrics with MOE and reliability inputs; growth and demand pressure. Top codes checked against all 2018–2025 releases. The 2025 home-value top code (3,000,001) is recognized, and unknown codes are caught | — |
| 5 HMDA and IRS | ~98% | IRS national. HMDA 2024 nationwide from the pinned One Year file: 3,223 counties, 54 state-level areas, the nation and 392 metros. Integrity checks, reconciled with the county extracts, cached extraction | P3 approval of the national scope (built as proposed); earlier years not listed |
| 6 Read API | 100% | 23 routes incl. map, series, scenarios and operator endpoints; OpenAPI; contract tests | — |
| 7 UI | ~95% | Next.js static UI served by the API: overview, profile (8 tabs incl. peers with robustness, geography-change warnings), map, compare, rankings, segments, forecasts (DM p-values, real-time record), scenarios, data. Browser tests on real data: journeys, 17 axe WCAG 2.1 A/AA scans and 10 checks of reflow at 320 px | Owner sign-off on the stack ([0003](decisions/0003-frontend-stack.md), proposal P6 in [0004](decisions/0004-blocked-work-proposals.md)); P2 saved settings |
| 8 Forecasting | ~95% | Baselines, ridge, walk-forward, empirical and adaptive conformal intervals chosen by interval score, point-in-time gating. Diebold–Mariano significance gate (`skill_not_significant`). Base-change and boundary-change cases are reported, not calibrated on. A hash-verified forecast ledger is scored as forecasts mature. API, UI. Version 4 | Household growth blocked; population 2–5 years lacks test origins; the real-time record needs matured horizons, the first in early 2027 |
| 9 Coverage and refresh | ~92% | National ACS, PEP, IRS, FHFA (including annual county indexes for 2,795 counties) and HMDA 2024. BLS LAUS for all states plus samples. Refresh script, job and admin endpoint ([coverage](research/coverage-report.md)). BLS key runbook ([bls-api-key.md](bls-api-key.md)) and request pacing | BLS counties and metros need the owner to register a key (P4) |
| 10 P1 analytics | ~88% | Change detection, peer ranks, rankings, mortgage scenarios ([spec](specs/scenarios.md)), segments and nearest peers with robustness to ACS sampling error ([spec](specs/segmentation.md)), market reports in JSON and printable HTML ([spec](specs/reports.md)) | Indices need the owner's scoring policy (P5); no composite is built without it |
| 11 Release validation | 100% | CI on Python 3.12 and 3.14 and Node 22 and 24, `validate.sh` (with audits), `dev.sh`, end-to-end tests, benchmarks, install and operations docs. Clean-clone install record. Branch coverage 92% (see below) | — |
| Corporate expansion module | ~45% | Contracts, lifecycle, mapping, event-study harness, power analysis on real panels ([spec](specs/international-corporate-expansion.md)) | Blocked on D1–D5 (P1): event source, EDGAR contact header, scope |
| School district module | ~40% | ACS district profiles, rankings, comparisons ([spec](specs/school-district-migration.md)) | Blocked on D1–D3 (P2): NCES and relationship files, flags, exclusions |

**Overall: about 90%** of the planned engineering scope, as the unweighted mean of the 13 rows (up from 85%). It is 0% of the required owner approvals.

M1–M3 now have a working UI over the real backend and a passing release validation, so their exit evidence is complete except owner approval.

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
- National HMDA 2024 matches the county extracts exactly (counts and medians) for 6 of the 7 sample counties. The 7th, 09003, is the legacy Hartford code, which is absent from the 2024 file. Of the 3.05M eligible loans, 296k have no county code. They count in the state and national totals only.
- The 2025 ACS home-value top code and the 2013 code-preserving boundary changes are recorded in 0002.

## Benchmarks

Measured 2026-12-05 on an Apple M2 (8 GB), macOS 26.2, Python 3.12.16 and Node 22.22.2, against `snap-18ef46a8de0ed31f` (national HMDA included). Concurrency was last measured on `snap-91d89872f4c90d81`. Rerun with `bash scripts/benchmark.sh` (Node must be on `PATH` for the page-load step).

| Step | Wall time | Peak RSS | Target |
|---|---|---|---|
| HMDA national download (666 MB) | 111 s | 47 MB | — |
| HMDA national ingest validation (CRC of 4.6 GB, header and sample rows) | 5.6 s | — | — |
| HMDA national extraction (first build only; then cached) | 69 s | 380 MB | — |
| Build processed snapshot, extraction cached | 77 s | 1.45 GB | bulk processing, < 4 GB |
| Build processed snapshot, uncached | 145 s | 1.55 GB | < 4 GB |
| Forecast run (3 targets, 3 interval methods, DM tests, ledger) | 24 s | 1.66 GB | — |
| API cold start | 41 ms | — | — |
| In-process serving | — | 164 MB | — |

**API latency, one client.** Warm, 20 runs per route.

| Route | p50 | p95 |
|---|---|---|
| health | 3 ms | 3 ms |
| profile | 15 ms | 16 ms |
| compare (3 metros) | 18 ms | 18 ms |
| migration | 26 ms | 27 ms |
| signals | 108 ms | 109 ms |
| rankings | 35 ms | 35 ms |
| forecasts | 7 ms | 7 ms |
| series | 11 ms | 11 ms |
| county map values | 99 ms | 100 ms |
| CSV export | 29 ms | 30 ms |
| county boundaries (1.5 MB) | 6 ms | 6 ms |
| segments (county) | 2 ms | 2 ms |
| segment and 10 peers, with 200-draw robustness | 20–110 ms | — |
| market report, HTML (metro) | 132 ms | 134 ms |
| market report, JSON (county) | 275 ms | 277 ms |

**Browser page loads** (Playwright, Chrome, `E2E_PERF=1`).

| Page | Cold | Warm | Target |
|---|---|---|---|
| Profile (metro) | 220 ms | 94 ms | < 2 s |
| Comparison (3 metros) | 177 ms | 123 ms | < 2 s |
| Forecasts (metro) | 146 ms | 62 ms | < 2 s |
| County map (3,222 counties) | 1,184 ms | 1,166 ms | < 3 s |

**Concurrency.** Mixed routes against a uvicorn server on loopback, 2 DuckDB threads per connection.

| Clients | Throughput | p50 | p95 | Max |
|---|---|---|---|---|
| 1 | 28 req/s | 17 ms | 102 ms | — |
| 4 | 64 req/s | 29 ms | 280 ms | — |
| 16 | 93 req/s | 87 ms | 493 ms | 812 ms |

Before the DuckDB thread cap, the 16-client p95 was 1.33 s.

## Test coverage

Branch coverage of `pipelines/` and `backend/app/`, measured 2026-12-05 with 180 backend tests. coverage.py runs as a one-off tool and is not a project dependency:

```sh
uv run --with 'coverage[toml]>=7.6' coverage run --branch --source=pipelines,backend/app -m pytest -q -p no:cacheprovider
uv run --with 'coverage[toml]>=7.6' coverage report -m
```

| Area | Statements and branches covered |
|---|---|
| All measured code | 92% (91% before the guard tests) |
| `pipelines/` | 93% |
| `backend/app/` (excluding Antigravity's `intelligence/`) | 93% |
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
| 8 | Dependency vulnerabilities | `pip-audit` and `npm audit` report none (2026-12-05). Run by `scripts/validate.sh --audit` and CI. | OK |
| 9 | Data-dir paths in view SQL | Built with f-strings from the operator's data directory. A quote in the path would break startup. Not reachable from requests. | Low; documented |
| 10 | Fair housing and privacy | Aggregates only. HMDA race, ethnicity and sex fields are never read. Signals are descriptive with no scores. The school spec excludes quality data and admission claims. Forecasts are labeled experimental. | OK |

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
| Versions | `FORECAST_VERSION` 4 and `SEGMENTS_VERSION` 2. The ledger keeps every earlier version's files |

## Open owner decisions

Specific options and recommendations for each blocked item are in [0004](decisions/0004-blocked-work-proposals.md).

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
- **Corporate expansion D1–D5:** event source, EDGAR contact header, domestic scope, display of announced jobs, and UI exposure.
- **School districts D1–D3:** NCES and relationship-file sources, military and group-quarters flagging, and exclusion of school performance data.
- **UI stack.** Next.js, TypeScript, Tailwind and MapLibre are implemented as a proposed choice ([0003](decisions/0003-frontend-stack.md)).

## Next stage

1. **Owner decisions P1–P6** in [0004](decisions/0004-blocked-work-proposals.md). Each lists the work that follows approval.
2. **Task 8:** score the forecast ledger as horizons mature. The first one-quarter FHFA horizons (target 2026Q4) mature when FHFA publishes that quarter in early 2027.
