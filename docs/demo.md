# Demonstration workflow

A 15–20 minute walk through the local MVP on real data. It follows the PRD §27 journey and adds the point-in-time, forecast and research-gate checks a reviewer should see. Every URL below is also exercised by the Playwright journey (`frontend/tests/e2e/`), so a passing `validate.sh` means each step works on the current snapshot.

## Before you start

```sh
bash scripts/validate.sh --no-e2e     # optional: confirms the environment (about 40 s)
bash scripts/dev.sh                   # UI + API on http://127.0.0.1:8000/
```

- Needs a built snapshot with forecasts and segments (README quick start). Check: `curl -s http://127.0.0.1:8000/api/v1/health` shows `"data_status":"ready"`.
- Do **not** set `RE_RESEARCH_PREVIEW=1` for a stakeholder demo. Step 8 shows the gate closed; open it only for an internal research review.
- The snapshot named in the footer of every page is the data of record. Say which one you are showing.

## Script

| # | Show | Open | What to point out |
|---|---|---|---|
| 1 | Overview | `/` | Data dates and coverage by source; everything is public, aggregate data, $0 |
| 2 | Market profile | `/explore/?geo=county:48453` (Travis County, TX) | Overview tab: each value carries its release, period and margin of error. Missing values say why, never zero |
| 3 | Buyers, homeowners, housing, migration | Tabs on the same page | HMDA 2024 purchase loans (nationwide file), owner mobility proxies, IRS filer migration beside PEP and ACS as separate universes. Homeowner mobility is a proxy, not turnover |
| 4 | Signals and peers | `?tab=signals`, then `?tab=peers` | Signals are descriptive: change with a 90% significance test, and a peer percentile withheld under 10 peers. No scores. Peers come with a robustness share under ACS sampling error |
| 5 | Point in time | Set "Point-in-time cutoff" to `2026-01-01` | ACS 2025 disappears and 2024 is shown. With an as-of date, FHFA values are hidden: the held FHFA file is a 2026 revision of the whole history |
| 6 | Compare three markets | `/compare/?geos=metro:12420,metro:19100,metro:26420&metric=acs_homeownership_rate` | One common release for all three, pairwise tests at 90%. **Export comparison values (CSV)** downloads one value row per market with its source, release, margin of error, and as-of date. Add `county:48453`: Travis lies inside the Austin metro, so that pair shows "Not tested (areas overlap)" |
| 7 | Map and rankings | `/map/?map_geo=state&metric=acs_median_home_value`, then `/rankings/` | One release and period per view; unreliable ACS values (CV > 30%) are excluded from rankings by the proposed policy and counted |
| 8 | Forecasts | `/forecasts/?geo=metro:12420` | Property-value change 1–3 quarters ahead (about 7 months at most). Every forecast says experimental. The targets table gives test skill, the Diebold–Mariano p-value and 80% interval coverage ± its clustered standard error. Status is "passes retrospective backtest, pending approval": revised FHFA history, no owner approval |
| 9 | Forecasts in the past | `/forecasts/?geo=metro:12420&as_of=2025-01-01` | Withheld: these forecasts use data that did not exist on that date |
| 10 | Real-time record | Bottom of `/forecasts/` | The ledger of forecasts as first issued. Nothing has matured; the first one-quarter horizons mature when FHFA publishes 2026Q4 in early 2027 |
| 11 | Segments | `/segments/?seg_geo=metro` | Fixed-seed clusters with a stability check and an honest structure label ("weak" or "continuum" where that is the finding) |
| 12 | Scenarios | `/scenarios/?geo=county:48453` | Payment arithmetic from stated inputs, seeded with the ACS median value; not lending advice |
| 13 | Report and export | Profile page: "Report" and "Export CSV" | The printable report repeats the same values and limitations. The CSV carries release, period, MOE and flags, with spreadsheet formulas neutralized |
| 14 | Research gates | `/expansion/`, `/school-districts/` | Corporate expansion answers 403 `owner_approval_pending` (P1 D5). School districts show ACS resident profiles; the NCES crosswalk waits on P2 D1, the institutional flag shows "Not assessed" (P2 D2) and no school quality or home-value premium is produced |
| 15 | Data and methods | `/data/` | Sources, attribution, reliability rules and what the application will not do |

## Talking points on limits

- **Forecasts are experimental.** They extrapolate each series' own history and know nothing about rates or supply. FHFA backtests run on revised history, so real-time accuracy may be lower; the ledger will measure it.
- **Population forecasts** pass at one year on only 3 regular test origins; two to five years are not judged.
- **No owner approval is recorded.** The application labels proposed policies as proposed and enforces the research gates itself. See [owner decisions](owner-decisions.md).
- **Rent and taxes** (`acs_median_gross_rent`, `acs_median_real_estate_taxes`) are Census medians of what renters pay and what owners report, not asking rents or tax rates. "$3,500+" and "$10,000+" are caps, flagged `top_coded`.
- **Scope.** Aggregate geographies only. HMDA race, ethnicity and sex fields are never read. Not for individual targeting, lending eligibility, underwriting or appraisal.

## If something looks wrong

- `curl -s http://127.0.0.1:8000/api/v1/health` reports `no_snapshot`, `not_built` or `invalid` with the next command to run.
- `uv run python scripts/sweep.py` checks every read route on the current snapshot in about 6 seconds.
- [Operations](operations.md) covers refresh, rollback and the admin token.
