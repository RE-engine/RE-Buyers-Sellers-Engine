# Release checklist

Run on the declared hardware. Record the output in `docs/progress.md`. Owner decisions are summarized in [owner-decisions.md](owner-decisions.md); the stakeholder walkthrough is [demo.md](demo.md); the technical handover is [handover.md](handover.md).

## Engineering checks

- [x] `bash scripts/validate.sh --audit` passes (2026-12-06, at `de6774d` after the final corrective pass: 234 backend tests, 24 unit tests, the static production build, the real-data route sweep, 49 browser tests on real data with 1 skipped, audits clean; earlier at `97758bb` with 227 and at `bf8b4e4` with 214). It covers the lockfile, the backend suite including end-to-end ingest → build → API, typecheck, unit tests, the static build, the route sweep and browser journey on real data, and both dependency audits.
- [x] Real-data route sweep (`uv run python scripts/sweep.py`, also run by `validate.sh`): every GET route for 7 geographies at 3 as-of settings, no 5xx, no `available_from` after `as_of`, every property-value horizon under 12 months, every forecast response labeled experimental (2026-12-06 at `de6774d`: 200 requests, no failures; every metric in the snapshot is catalogued).
- [x] `bash scripts/benchmark.sh` meets the PRD targets on recorded hardware (2026-12-06, Apple M2, at `de6774d`): pages 69–210 ms, map 1.22 s (< 3 s), standard queries under 110 ms (< 1 s), cached forecasts 7 ms, serving memory 195 MB (< 4 GB).
- [ ] Fresh install from a clean clone follows `docs/installation.md` exactly, with empty uv and npm caches and a full re-download (about 2.2 GB), then build, forecasts, segments and `validate.sh --audit`. 2026-12-06 at `bf8b4e4`: every step passed for all sources except BLS, whose keyless daily quota was already used; the one BLS browser assertion therefore failed (details in installation.md). Tick after a run with BLS data, on a day with quota or with `BLS_API_KEY`. Not repeated after the integration: no BLS request was made while the quota was in doubt, and the integration needed no download (only a rebuild).
- [ ] The PRD §27 journey works by hand: run [demo.md](demo.md) steps 2–8 and 13 (select a market; view buyer, homeowner, housing and migration data; compare three markets; inspect forecasts and their validation; export a CSV).
- [x] Security review in `docs/progress.md` is current (2026-12-06):
  - loopback bind and Host allow-list;
  - no CORS, and a CSP on UI pages;
  - parameterized SQL, including the new comparison overlap lookup;
  - no mutation routes without authorization;
  - CSV formula neutralization;
  - dependency scan results.

## Statistical and scope checks

- [x] Every forecast shown is labeled experimental unless an owner approved its target (decision 0001). Property-value horizons stay under 12 months (checked by the sweep, the forecast run's assertion and the record validator).
- [x] Model and interval-method selection use only truths observed before the test window (forecast version 5).
- [x] As-of views show no value from a later release, FHFA revisions included: signals and their peers, the expansion event study, and school district institutional flags (fixed 2026-12-06); the sweep checks every route.
- [x] As-of expansion views show only what was known on the date: status rebuilt from dated history and milestones, no later milestones, evidence, revisions or realized figures, and event-study eligibility uses that status and anchor dates on or before `as_of` (2026-12-06).
- [x] Significance tests are not applied to overlapping geographies in comparisons.
- [x] Metro FHFA coverage includes the 13 metros FHFA publishes only as metropolitan divisions, derived from all of their divisions and labeled `derived` (transform version 2). The API serves only catalogued metrics, and the sweep fails on a metric without a catalog entry.
- [x] HMDA national aggregates reconcile: each metro equals the sum of its member counties, the nation equals the states plus loans without a state, age distributions add up to the eligible count, and the sample-county extracts match exactly.
- [ ] Research modules stay behind their gates until the owner decides. Corporate expansion routes answer 403 `owner_approval_pending` without `RE_RESEARCH_PREVIEW=1` (P1 D5). The school district premium study answers 403 `out_of_approved_scope`. NCES sources stay `approved: false` (P2 D1). Never ship with `RE_RESEARCH_PREVIEW=1` set. (Verified by the sweep on 2026-12-06; tick at release time on the release machine.)

## Owner gates (not engineering)

- [ ] Owner gates in decision 0001 are recorded as approved or still open. No release claims approval it does not have.
- [ ] The forecast targets to show are approved, or stay labeled "pending approval".
- [ ] The corporate expansion register is analyst-verified before any D5 decision. Every one of the 87 events now cites a specific release (agent audit, 2026-12-06); no analyst has reviewed them.
- [x] `alex/development` merged into `main` ([PR #3](https://github.com/RE-engine/RE-Buyers-Sellers-Engine/pull/3), 2026-12-07). This does not approve the gates above.
