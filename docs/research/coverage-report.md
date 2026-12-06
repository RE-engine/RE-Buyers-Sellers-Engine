# National coverage report

Snapshot `snap-2708c92ed9b76105`, built 2026-12-05. Counts are distinct geographies with at least one observation.
The geography table holds 52 states (50, DC and Puerto Rico), 3,234 counties, 410 metros (OMB 2023) and 13,552 school
districts.

| Source | State | County | Metro | Periods | Scope |
|---|---|---|---|---|---|
| ACS 1-year and 5-year | 52 | 3,231 | 410 | 2014–2025 | National. School districts: 11,027 unified, 2,009 elementary and 516 secondary |
| PEP vintages 2011–2025 | 51 | 3,156 | 387 | 2010–2025 | National. No Puerto Rico in the county file used; CT planning regions from vintage 2022 |
| IRS SOI migration | 51 | 3,153 | 393 | 2018–19 to 2022–23 | National |
| FHFA HPI | 51 | — | 373 | 1975–2026 Q3 | FHFA publishes metro indexes for 2023 CBSAs; 12,116 rows for retired MSA codes are excluded |
| BLS LAUS | 52 | 7 | 2 | 2017-01 to 2026-10 | **Sample**: every state, the sample counties and metros |
| HMDA LAR aggregates | — | 7 | 1 | 2018–2025 | **Sample**: the Austin metro members, Loving County and legacy Hartford County |

## Gaps and what closes them

| Gap | Cause | To close |
|---|---|---|
| BLS LAUS counties and metros | Anonymous API use allows 25 series per request and 25 requests a day. National coverage is about 14,700 series, or roughly 294 keyed requests | Register a free BLS API key (decision 0001 credential gate), set `BLS_API_KEY` and run `scripts/refresh.py --source bls_laus --force`. The catalog switches to every area in `configs/bls_laus_areas.json` automatically |
| BLS flat files | BLS refuses automated downloads without a contact User-Agent | Owner decision on which contact to send; not needed once the API key is registered |
| HMDA national | About 3,200 counties × 8 years of Data Browser extracts, or the multi-gigabyte national LAR files | Size and budget decision (decision 0001) |
| Connecticut | Legacy counties (09001–09015) have no BLS series after 2022; PEP and ACS use planning regions (09110–09190) from 2022 | No splice. Values keep their own geography vintage; an approved crosswalk is still pending |
| Metros not in OMB 2023 | FHFA and older IRS files use retired MSA codes | Excluded, not remapped; counted in each build's `build.json` |

## Refresh

`configs/refresh.yaml` refreshes BLS LAUS and FHFA HPI at most once every 24 hours (BLS and FHFA publish monthly).
Annual sources are refreshed on demand with `--source`. See [operations](../operations.md).
