# Release checklist

Run on the declared hardware. Record the output in `docs/progress.md`.

- [ ] `bash scripts/validate.sh --audit` passes. It covers the lockfile, the backend suite including end-to-end ingest → build → API, typecheck, unit tests, the static build, the browser journey on real data, and both dependency audits.
- [ ] `bash scripts/benchmark.sh` meets the PRD targets on recorded hardware: cached dashboard < 2 s, standard query < 1 s, map < 3 s, cached forecast < 1 s, serving memory < 4 GB.
- [ ] Fresh install from a clean clone follows `docs/installation.md` exactly, including ingest and build.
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
