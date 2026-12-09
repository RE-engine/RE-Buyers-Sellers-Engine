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

## Release candidate v3 (2026-12-06)

- [x] `validate.sh --audit` on `alex/integration-2026-12-06-v3` against an isolated v5 build of
  `snap-5fee0f4b1d90352f`:
  - first run (`797516b`): 3 frontend accessibility failures;
  - after re-merging `alex/development` at `cd0f370`: all checks passed (308 backend tests, 47 unit tests,
    typecheck, build, sweep, 68 browser tests with 1 skipped by design, audits clean).
- [x] Benchmarks within targets (map 0.89 s warm, peak RSS 224 MB). Backup create, restore and verify are clean.
- [x] The three accessibility failures were fixed and committed by Antigravity (`80b2f4b`), and the candidate was
  re-validated with 0 failures.
- [ ] Human approval to promote.

## Release candidate v1 (2026-12-08, `alex/release-v1`)

- [x] `main`, Antigravity's `alex/integration-v13` and its uncommitted worktree, and `alex/nationwide-backend` integrated;
  uncommitted work backed up to `backup/*-20261208` branches first ([progress](progress.md#release-candidate-v1-2026-12-08-alexrelease-v1)).
- [x] `validate.sh --audit` against v14 snapshot `snap-588c3d291113130f`: all checks passed (414 backend tests,
  61 unit tests, typecheck, build, 456-request sweep, 91 browser tests with 1 skipped by design, audits clean).
- [x] Forecasts and segments rerun with the integrated code reproduce the snapshot's results exactly.
- [x] Benchmarks within targets on an Apple M2 (all API p95 < 1 s, map 0.99 s warm, peak RSS 312 MB).
- [x] Research gates checked by direct API requests with `RE_RESEARCH_PREVIEW` unset (expansion 403, school premium 403).
- [x] Consolidated (fast-forward, no force-push) with `alex/v1-followup` and `alex/ui-institutional` at `4bf414c`. Final
  `validate.sh --audit`: 421 backend tests, 61 unit tests, typecheck, build, 456-request sweep with no server errors,
  92 browser tests including axe accessibility, audits clean. Benchmarks: all API p95 < 1 s, map 0.93 s warm, peak
  RSS 286 MB ([release notes](release-notes.md#validation)).
- [x] Branches reconciled. `origin/claude/sharp-johnson-2b2m5k` has the same tree as `main`. `build/foundation` and
  `task/irs-county-ingestion` (2026-11-30 to 12-02) are a superseded prototype whose IRS ingestion lives in
  `pipelines/irs`. `backup/*` branches are preserved, not merged.
- [ ] Analyst review of the 87 expansion events (`docs/research/expansion-review-queue.csv`; 0 confirmed).
- [ ] Nationwide BLS LAUS (needs `BLS_API_KEY`, or approved flat files with `BLS_CONTACT`) and nationwide HMDA 2018–2023 (pinned; decision 8).
- [ ] Clean-clone install on a second machine and human stakeholder walkthrough.
- [ ] Human approval to merge the pull request into `main`.

## Promotion

**Run nothing here without the required approval.** Never force-push.

**1. Done for `cd0f370`.** Repeat only if `alex/development` moves again: bring the new commits into the candidate and re-validate in its worktree. Use an
isolated data directory: raw symlinked, metadata copied.

```sh
cd <worktree of alex/integration-2026-12-06-v3>
git merge --no-ff alex/development -m "Re-integrate alex/development into candidate v3"
export PATH=$HOME/.nvm/versions/node/v22.22.2/bin:$PATH
D=/path/to/isolated-data   # raw -> ../RE-Engine-Backend/data/raw (symlink); metadata copied
RE_DATA_DIR=$D uv run python -m pipelines.build
RE_DATA_DIR=$D uv run python -m backend.app.forecasting.run
RE_DATA_DIR=$D uv run python -m backend.app.analytics.segments
RE_DATA_DIR=$D E2E_PORT=8811 bash scripts/validate.sh --audit   # must end "validate: all passed"
```

**2. With your approval, fast-forward `alex/development`** in the main checkout, only when its tree is clean.
Antigravity must have committed everything and stopped editing.

```sh
cd <repository root>
git status --short          # only the untracked m0-draft-backup-x9g178jd/ may appear
git merge --ff-only alex/integration-2026-12-06-v3
# that checkout's data/ is a separate record: ingest the 12 new ACS releases, then rebuild
uv run python scripts/ingest.py --source acs && uv run python -m pipelines.build
uv run python -m backend.app.forecasting.run && uv run python -m backend.app.analytics.segments
```

**3. Push and open a PR to `main`,** only with the approvals in [the decision matrix](owner-decision-matrix.md).
Do not merge the PR without them.

```sh
git push origin alex/development
gh pr create --base main --head alex/development \
  --title "Internal MVP release candidate v3" --body-file docs/release-notes.md
```

**Rollback.** Every branch and commit is kept: `alex/integration-2026-12-06`, `-v2`, `-v3` and
`alex/backend-intelligence`. A data rollback is `uv run python scripts/rollback.py <snapshot>`; the previous one
is `snap-ad524afffd000e96`.
