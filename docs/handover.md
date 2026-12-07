# Technical handover

State of `alex/development` at the end of the final corrective pass (2026-12-06). Nothing is pushed or merged. Detail is in [progress.md](progress.md); release steps in [release-checklist.md](release-checklist.md); owner items in [owner-decisions.md](owner-decisions.md).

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

## Final corrective pass (Antigravity release audit)

Each finding was reproduced by a regression test that failed on the old code. Commits: `2aba91d` expansion as-of views, `ddf00eb` CCD 052 ZIP member, `24a1d65` school district as-of flags, re-ranking and `change_metric` validation, `ac8c8fa` SQL path quoting, `de6774d` FHFA summary keys with frequency; the docs commit follows. Details in [progress.md](progress.md#final-corrective-pass-2026-12-06).

## External blockers (not engineering defects)

- **BLS quota.** The clean-clone item stays unticked: the keyless daily quota was used on 2026-12-06, and no BLS request is repeated while limited. Rerun on a day with quota or with a registered `BLS_API_KEY` (owner item P4).
- **Owner approvals.** Decision 0001 gates, P1–P6, items 9 (FHFA availability date) and 17, the stack (0003), the forecast targets. 0 are recorded.
- **Expansion register.** 87 events cite a specific release; no analyst has verified them (needed before P1 D5).
- **NCES sources.** Stay `approved: false` until P2 D1; the school district module runs in its no-crosswalk state on real data.
- **Manual journey.** [demo.md](demo.md) steps 2–8 and 13 by the owner.
- **Merge.** `alex/development` into `main` needs owner approval.

## Operating notes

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
