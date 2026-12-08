# Technical handover

State of `alex/development` at the end of the final corrective pass (2026-12-06). It was merged into `main` through [PR #3](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/3) on 2026-12-07, followed by PRs #4 and #5 ([progress](progress.md#merged-to-main-2026-12-07)). The verification below is dated and predates the merge. Detail is in [progress.md](progress.md); release steps in [release-checklist.md](release-checklist.md); owner items in [owner-decisions.md](owner-decisions.md).

## Verified (2026-12-06, at `de6774d`, snapshot `snap-18ef46a8de0ed31f`, transform version 2)

| Area | Evidence |
|---|---|
| Full validation | `bash scripts/validate.sh --audit`: lockfile check, 234 backend tests, typecheck, 24 unit tests, static production build (14 pages), real-data route sweep (200 requests, no failures), 49 browser tests on real data (19 axe WCAG 2.1 A/AA scans, 12 reflow checks at 320 px; 1 performance test skipped, run by `benchmark.sh`), pip-audit and npm audit clean |
| Runtimes | Python 3.12 (pinned), 3.13, 3.14: 234 tests each. Node 22.22.2 (pinned) and 24.14.1: typecheck, unit tests, build |
| Coverage | 91% branch coverage of `pipelines/` and `backend/app/` (95% outside the intelligence modules) |
| Performance | PRD targets met: pages 69–210 ms, county map 1.22 s (target 3 s), standard queries under 110 ms, event study 0.7 s, serving memory 195 MB (target 4 GB) |
| As-of correctness | Strict `available_from <= as_of` everywhere, including signals, peers, the expansion event study and school district institutional flags. Expansion events are rebuilt as known on the date (status, milestones, evidence, figures). FHFA has no verified release date, so FHFA is absent from any as-of view until owner item 9 |
| Snapshot immutability | Raw snapshots are content-addressed and never rewritten; processed builds go to `processed/<snapshot>/v<TRANSFORM_VERSION>/` and are reused, not overwritten |
| Gates | Expansion routes 403 `owner_approval_pending` without `RE_RESEARCH_PREVIEW=1`; premium study 403 `out_of_approved_scope`; NCES sources `approved: false`. Checked by the sweep |
| Scope | $0 budget, public data, no keys, aggregate geographies only. Property-value forecasts 1–3 quarters (at most about 7 months after the information date), all labeled experimental |

## Backend intelligence pass (2026-12-06, branch `alex/backend-intelligence`)

Worked in the separate worktree `../RE-Engine-Backend`, so the uncommitted frontend work in the main checkout was
not touched. Not pushed or merged. Verified on snapshot `snap-53e41776cc505032`, transform version 3: `bash
scripts/validate.sh` passed with 257 backend tests, typecheck, 24 frontend unit tests, build, a sweep of 262
requests and 49 browser tests on real data. `pip-audit` is clean.

| Area | Result |
|---|---|
| New data | Census BPS county permits 2014–2025 (3,073 counties; metros from complete members), BLS QCEW covered jobs 2014–2025, Freddie Mac PMMS weekly rates since 1971. Realtor.com listings built but gated (owner item 18). [Sources](research/market-data-sources.md) |
| Indices | Seven experimental indices and an opportunity ranking at `/api/v1/indices*` ([spec](specs/market-indices.md)). Out of sample, none beats price momentum on 9-month metro price change ([validation](research/index-validation.md)) |
| Freshness | `/api/v1/data/freshness`: 9 sources fresh, Realtor.com missing (gated) |
| Expansion | 78 of 87 events corroborated by a primary source, 5 by news only, 4 leads for the analyst ([report](research/expansion-verification.md)) |
| Schools | The premium study stays disabled; the reasons are in [school-premium-evaluation.md](research/school-premium-evaluation.md) |
| Frontend | No frontend file changed. The additive API changes for Antigravity are in [intelligence/backend-api-changes-2026-12-06.md](intelligence/backend-api-changes-2026-12-06.md) |

**After merging, rebuild:** `TRANSFORM_VERSION` 3 reads `processed/<snap>/v3/`, so ingest the new sources and run the
build, forecasts and segments. The steps are in the API-changes note.

## Second backend pass (2026-12-06, branch `alex/backend-intelligence`)

Verified on snapshot `snap-ad524afffd000e96`, transform version 4, forecast version 6. On this branch,
`bash scripts/validate.sh --audit` passed:

- 270 backend tests;
- typecheck, 24 frontend unit tests and the build;
- a sweep of 262 requests with no failures;
- 49 browser tests;
- `pip-audit` and `npm audit` clean.

| Area | Result |
|---|---|
| Data | Monthly BPS county permits 2000-01 to 2026-10 (2015-04 refused by the server; about 800 counties a month before 2022, about 3,000 since). Quarterly QCEW employment 2014Q1–2026Q2. First-availability dates from measured lags. `backup.py verify`: 650 artifacts, 0 problems |
| Forecast policy | The 1–5 year population forecasts broke the under-12-month rule; population is now research-only. A national monthly target was added. Both clocks are asserted at run time and in the sweep ([methodology](methodology.md#forecasts)) |
| Forecast skill (test window 2015+) | Skill against naive (MAE reduction), Diebold–Mariano p < 0.01 for all: purchase-only 0.40 / 0.47 / 0.47 (h = 1–3 quarters), all-transactions 0.24 / 0.36 / 0.40, national monthly 0.60–0.62. 80% intervals cover 0.74–0.80 |
| Covariates | Permits, rates, jobs, migration and expansion did not beat momentum in a pre-registered test. The holdout gains are post hoc; not adopted ([research](research/forecast-covariates.md)) |
| Indices | API now gives each index's kind (descriptive), validation evidence, limitations and coverage. Equal weights kept after comparison with PCA and validated weights; international migration flagged ([validation](research/index-validation.md)) |
| Expansion | Citations fixed for Kubota, Tokyo Electron, Hyundai and AstraZeneca. Point-in-time figure errors fixed in 5 more events. 82 confirmed, 5 news-only, 0 unverified ([report](research/expansion-verification.md)) |
| Schools | Attendance-zone and enrollment options documented; nothing ingested (D1 and D3) ([investigation](research/school-attendance-boundaries.md)) |
| Production | Request IDs, JSON access and error logs, optional rate limit, ETag/304, backup and verify script, licensing audit ([operations](operations.md), [licensing](licensing.md)) |
| API contract | All changes are additive except that population forecasts are removed. Listed for Antigravity in [backend-api-changes-2026-12-06.md](intelligence/backend-api-changes-2026-12-06.md) |

**Integration status.** `alex/integration-2026-12-06` is `alex/development` (Antigravity's three frontend
commits) merged with this branch. The merge had no conflicts, and this branch changes no frontend file.
`alex/development` itself is not updated. On the candidate, `validate.sh --audit` passes every step except two
320 px reflow checks in Antigravity's new pages:

| Page | Overflow | Cause |
|---|---|---|
| `/explore/?geo=metro:12420&tab=peers` | 95 px | The "How this market compares" and "Most similar metros" tables are not inside a horizontally scrolling wrapper |
| `/indices/` | 1 px | The "Min population" select |

The same checks pass on `alex/development` against its older snapshot, where those pages render less data. The fix
belongs in the frontend (wrap the tables in `overflow-x-auto`; let the select shrink). It was left to Antigravity,
which was active on that branch.

**To finish:**

1. Antigravity fixes the two reflow issues.
2. Rerun `validate.sh` on the candidate.
3. With the owner's approval, fast-forward `alex/development` to it.
4. Ingest BPS and QCEW (`scripts/ingest.py --source building_permits --source bls_qcew`), then run the build,
   forecasts and segments.

## Third backend pass (2026-12-06, branch `alex/backend-intelligence`)

Verified on snapshot `snap-ad524afffd000e96`, transform version 5, forecast version 6. On this branch `bash scripts/validate.sh --audit` passed: 306 backend tests; typecheck (after clearing a stale, git-ignored `frontend/.next` cache left by an earlier candidate build, which typecheck reads before the build regenerates it); 24 frontend unit tests and the build; a sweep of 299 requests with no failures; 49 browser tests (1 performance test skipped by design); `pip-audit` and `npm audit` clean.

| Area | Result |
|---|---|
| Phase 1 corrections | Explicit product precedence (acs5 before acs1 on ties) at every release-ordering site; school district flags use one product. Derived ACS rates now carry `cv:` grades (326,010 derived values graded). Every observation records `availability_basis`. As-of responses list `excluded_undated_releases` (FHFA master, HMDA 2020–2022 national files). Home price momentum uses one FHFA release per geography. Each fix has a test that fails on the old code |
| Screening | `/screen` and `/screen.csv`: 1–6 threshold filters, sorting, reliability, as-of, a reproducible config; filters only, never a score ([spec](specs/screening.md)) |
| Analytics | `/analytics/distribution` and `/relationship`, withheld below 30 geographies ([spec](specs/analytics.md)) |
| Data quality | `/data/quality`: 398 series; 347 ok, 28 unreliable (mostly mover-from-abroad rates), 16 incomplete, 7 undated, 7 unavailable (IRS gross flows for metros, null by design) |
| Risk and calculators | `/geographies/{type}/{id}/risk` (FHFA drawdown history, stated shocks in context); `/calculators/rent-vs-buy` and `/seller-proceeds` on user assumptions only ([risk](specs/risk.md), [calculators](specs/calculators.md)) |
| Ingestion | `ingest.py --dry-run`; verified `scripts/rollback.py` ([operations](operations.md#refresh)) |
| Sources and geography | Assessments only; nothing new ingested. ACS rent and tax tables wait on verified censoring codes; HUD FMR and the next geography level wait on owner decisions 24 and 25 ([sources](research/data-source-assessment.md), [geography](research/geography-expansion.md)) |
| Research | No new hypothesis was tested: the 2024+ holdout has already been used once, and reusing it would overfit it. The next honest evidence is the forecast ledger, which has no matured forecasts yet |
| API contract | All additive; listed in [backend-api-changes-2026-12-06.md](intelligence/backend-api-changes-2026-12-06.md). Antigravity's new screener (client-side over `/map`) and data page (`/data/freshness`) keep working; `/screen` and `/data/quality` are optional server-side replacements |

**Integration candidate v2.** `alex/integration-2026-12-06-v2` (local only, `dbfd1a8`) is `alex/development` at
`193134c` (Antigravity's five new commits, committed, clean tree) merged with this branch. No conflicts; this branch
changes no frontend file. `validate.sh --audit` on it, against this branch's v5 build: lockfile, 306 backend tests,
typecheck, 42 frontend unit tests, build, route sweep and both dependency audits pass. The browser suite has 47 passed,
1 skipped and **13 failed, all in frontend markup**:

| Failing checks | Cause | Fix (frontend, Antigravity) |
|---|---|---|
| 10 axe scans (profile tabs, scenarios) | `label-content-name-mismatch` (WCAG 2.5.3): the watch button's `aria-label` "Add to watchlist" does not contain its visible text "☆ Watch" (`frontend/src/components/Shell.tsx:166-169`) | Drop the `aria-label`, or start it with the visible words ("Watch: add to watchlist") |
| 1 axe scan (forecasts) | The same rule on an element styled `hover:text-ink` | Make its accessible name contain its visible text |
| 2 reflow checks at 320 px (profile peers, indices) | Unchanged from the second pass: tables without a horizontal scroll wrapper; the "Min population" select | `overflow-x-auto` wrapper; let the select shrink |

These are not backend regressions. They do not weaken any test, and none was skipped to pass. Until they are fixed,
the candidate is not ready to fast-forward `alex/development`, and doing so needs the owner's approval in any case.

## Final release pass (2026-12-06, candidate v3)

**Candidate.** `alex/integration-2026-12-06-v3` (local only) is `alex/development` at `9fded20`, merged with
`alex/backend-intelligence` at `4e598f0`, plus a documentation commit. The merge had no conflicts.

**Data.** Built in an isolated data directory: raw data symlinked read-only, metadata copied. The snapshot is
`snap-5fee0f4b1d90352f`, transform version 5, forecast version 6. Its content hash matches the working build.

**Results.** See [release notes](release-notes.md) for the table.
- After `alex/development` was re-merged at `cd0f370`, `validate.sh --audit` ends "all checks passed":
  - 308 backend tests and 47 frontend unit tests;
  - typecheck and build;
  - the sweep, with no failures;
  - 68 browser tests passed, 1 skipped by design;
  - both dependency audits clean.
- Benchmarks are within targets.
- The first run had 3 accessibility failures, on `/data/`, `/screener/` and `/history/`. Antigravity fixed them in
  `80b2f4b`.

**Backend work in this pass:**
- ACS B25064 and B25103, with verified cap codes. The guard flags any future open-interval code that is not
  recognised.
- Capped medians are now left out of analytics statistics.
- The backup lock is now probed with `flock`.
- [Decision matrix](owner-decision-matrix.md) and [acquisition plans](research/acquisition-plans.md).

**Development stops here.** The candidate is ready for human review. Promotion commands are in
[release-checklist.md](release-checklist.md#promotion), step 2 onward.

[Known limitations](known-limitations.md).

## Final corrective pass (Antigravity release audit)

Each finding was reproduced by a regression test that failed on the old code. Commits: `2aba91d` expansion as-of views, `ddf00eb` CCD 052 ZIP member, `24a1d65` school district as-of flags, re-ranking and `change_metric` validation, `ac8c8fa` SQL path quoting, `de6774d` FHFA summary keys with frequency; the docs commit follows. Details in [progress.md](progress.md#final-corrective-pass-2026-12-06).

## External blockers (not engineering defects)

- **BLS quota.** The clean-clone item stays unticked: the keyless daily quota was used on 2026-12-06, and no BLS request is repeated while limited. Rerun on a day with quota or with a registered `BLS_API_KEY` (owner item P4).
- **Owner approvals.** Decision 0001 gates, P1–P6, items 9 (FHFA availability date) and 17, the stack (0003), the forecast targets. 0 are recorded.
- **Expansion register.** 87 events cite a specific release; no analyst has verified them (needed before P1 D5).
- **NCES sources.** Stay `approved: false` until P2 D1; the school district module runs in its no-crosswalk state on real data.
- **Manual journey.** [demo.md](demo.md) steps 2–8 and 13 by the owner.

## Operating notes

- Lint with `uv run ruff check .` (also run by CI and `validate.sh`).
- Node is not on PATH by default here: `export PATH=$HOME/.nvm/versions/node/v22.22.2/bin:$PATH`.
- The existing v2 build keeps its old `division_parents` summary keys (`parent:metric`); the next build writes `parent:metric:frequency`. Observation rows are unaffected.
- Never ship with `RE_RESEARCH_PREVIEW=1` set.

## Final release stabilization (Frontend on `alex/development`)

Stabilized the frontend against third-pass backend integration candidate `alex/integration-2026-12-06-v2` and snapshot `snap-ad524afffd000e96` (`v5`, `RE_RESEARCH_PREVIEW=1` for browser tests):

- **Commits on `alex/development`:** `1b1f52d` (Part A accessibility/reflow fixes + Part B v5 API integrations), `e046d8c` (E2E `a11y` & 320 px coverage for `screener`, `workspace`, `reports`, `historical replay`), `9fded20` (`.gitignore` `/reports/` anchor), `80b2f4b` (accessibility focus/label fixes on `data`, `history`, `screener` + unit regressions), followed by this handover doc update.
- **Resolved browser defects:** WCAG 2.5.3 `label-content-name-mismatch` on `Shell.tsx` Watch button and `forecasts/page.tsx`; 320 px horizontal overflow in `SegmentPeers.tsx` tables and `indices/page.tsx` min-population `<select>`; `scrollable-region-focusable` (`tabIndex={0}` + `aria-label`) on `data/page.tsx` and `history/page.tsx`; form label violations on `history/page.tsx` (`Comparison Date B (as of)`) and `screener/page.tsx` (`Additional display column`).
- **Integrated third-pass backend APIs & metadata:** `/api/v1/screen`, `/api/v1/screen.csv`, `/api/v1/analytics/distribution` (`minimum_n=30`, `modified_z`, withholding below 30), `/api/v1/analytics/relationship` (95% Fisher-z CI, Spearman, `period_mismatch`), `/api/v1/data/quality`, `/api/v1/geographies/{type}/{id}/risk`, `/api/v1/calculators/rent-vs-buy`, `/api/v1/calculators/seller-proceeds`, `availability_basis`, and `excluded_undated_releases`.
- **Verified integration checks (after `80b2f4b`):**
  - Frontend typecheck & unit tests: `tsc --noEmit` clean; `vitest run` **47 passed** across 7 files (`stabilization.test.tsx`, `workflows.test.tsx`, `metrics.test.tsx`, `indices.test.tsx`, `intelligence.test.tsx`, `lib.test.ts`, `export.test.ts`).
  - Static export build: `node scripts/copy-map-worker.mjs && ./node_modules/.bin/next build --webpack` built all 19 routes cleanly (`out/maplibre/maplibre-gl-worker.mjs` included; note `prebuild` only runs automatically via `npm run build`, so run `copy-map-worker.mjs` first when invoking `next build` directly).
  - Merged integration backend (`alex/integration-2026-12-06-v2` + `alex/development` at `80b2f4b`): `pytest -q` **306 passed, 1 warning**.
  - Full Playwright E2E + performance suite (`E2E_PERF=1`): **69 passed, 0 failed** across `a11y.spec.ts` (including 320 px reflow across all routes), `institutional.spec.ts`, `intelligence.spec.ts`, `journey.spec.ts`, and `perf.spec.ts` (`profile (metro)` `171/163 ms`, `comparison (3 metros)` `300/241 ms`, `forecasts (metro)` `179/132 ms`, `map (3,222 counties)` `1005/875 ms`).
- **Branch hygiene:** Nothing merged or pushed; backend source files in `/Users/alexpark/Projects/RE-Engine-Backend` and shared snapshots remain untouched.
