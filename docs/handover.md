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
