# Release checklist

Run on the declared hardware. Record the output in `docs/progress.md`.

- [x] `bash scripts/validate.sh --audit` passes (2026-12-05, after the merge: 204 backend, 21 unit, 49 browser tests on real data, audits clean). It covers the lockfile, the backend suite including end-to-end ingest → build → API, typecheck, unit tests, the static build, the browser journey on real data, and both dependency audits.
- [x] `bash scripts/benchmark.sh` meets the PRD targets (2026-12-05, Apple M2; see progress.md) on recorded hardware: cached dashboard < 2 s, standard query < 1 s, map < 3 s, cached forecast < 1 s, serving memory < 4 GB.
- [ ] Fresh install from a clean clone follows `docs/installation.md` exactly, including ingest and build. Done with empty caches against existing data, in 114 s (commit `95e35e9`); a full re-download (about 2.1 GB) has not been repeated since the national HMDA file was added.
- [ ] The PRD §27 journey works by hand: select a market; view buyer, homeowner, housing and migration data; compare three markets; inspect forecasts and their validation; export a CSV.
- [ ] Security review in `docs/progress.md` is current:
  - loopback bind and Host allow-list;
  - no CORS, and a CSP on UI pages;
  - parameterized SQL;
  - no mutation routes without authorization;
  - CSV formula neutralization;
  - dependency scan results.
- [ ] Every forecast shown is labeled experimental unless an owner approved its target (decision 0001). Property-value horizons stay under 12 months.
- [ ] Owner gates in decision 0001 are recorded as approved or still open. No release claims approval it does not have.
- [ ] Research modules stay behind their gates until the owner decides. Corporate expansion routes answer 403 `owner_approval_pending` without `RE_RESEARCH_PREVIEW=1` (P1 D5). The school district premium study answers 403 `out_of_approved_scope`. NCES sources stay `approved: false` (P2 D1). Never ship with `RE_RESEARCH_PREVIEW=1` set.
- [ ] The corporate expansion register is analyst-verified (specific release per event) before any D5 decision.
- [x] Real-data sweep of every GET route at three as-of dates: no 5xx errors, no look-ahead, every property-value horizon under 12 months (progress.md, Real-data validation).
