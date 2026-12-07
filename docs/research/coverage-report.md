# National coverage report

Snapshot `snap-18ef46a8de0ed31f`, built 2026-12-06 (HMDA rows; other sources unchanged from `snap-91d89872f4c90d81`). Counts are distinct geographies with at least one observation.
The geography table holds 52 states (50, DC and Puerto Rico), 3,234 counties, 410 metros (OMB 2023) and 13,552 school
districts.

| Source | State | County | Metro | Periods | Scope |
|---|---|---|---|---|---|
| ACS 1-year and 5-year | 52 | 3,231 | 410 | 2014–2025 | National. School districts: 11,027 unified, 2,009 elementary and 516 secondary |
| PEP vintages 2011–2025 | 51 | 3,156 | 387 | 2010–2025 | National. No Puerto Rico in the county file used; CT planning regions from vintage 2022 |
| IRS SOI migration | 51 | 3,153 | 393 | 2018–19 to 2022–23 | National |
| FHFA HPI | 51 | — | 373 | 1975–2026 Q3 | FHFA publishes metro indexes for 2023 CBSAs; 12,116 rows for retired MSA codes are excluded |
| FHFA annual county HPI (developmental) | — | 2,612 in 2025 | — | 1975–2025 | National. Small counties are suppressed by FHFA and shown as unavailable. Available from the workbook's stated update date |
| BLS LAUS | 52 | 7 | 2 | 2017-01 to 2026-10 | **Sample**: every state, the sample counties and metros |
| HMDA LAR aggregates, 2024 | 54 (incl. PR, GU, VI) | 3,223 | 392 of 393 | 2024 | **National** from the pinned 2024 One Year file. Nation total 3,054,134 eligible purchase originations. Kahului-Wailuku (27980) has no value: member Kalawao County (15005) never appears in HMDA |
| HMDA LAR aggregates, other years | — | 7 | 1 | 2018–2023, 2025 | **Sample**: the Austin metro members, Loving County and legacy Hartford County (Data Browser county extracts) |

## Gaps and what closes them

| Gap | Cause | To close |
|---|---|---|
| BLS LAUS counties and metros | Anonymous API use allows 25 series per request and 25 requests a day. National coverage is about 14,700 series, or roughly 294 keyed requests | Register a free BLS API key (decision 0001 credential gate), set `BLS_API_KEY` and run `scripts/refresh.py --source bls_laus --force`. The catalog switches to every area in `configs/bls_laus_areas.json` automatically |
| BLS flat files | BLS refuses automated downloads without a contact User-Agent | Owner decision on which contact to send; not needed once the API key is registered |
| HMDA national, years other than 2024 | Each year is a separate pinned file of about 0.63–0.67 GB, and each needs its own schema check. 2024 shows why: the national file differs from the Data Browser extracts in one column name and in state codes. The Data Browser aggregates endpoint cannot apply the metric's filters, so its counts would be a different metric | Add a year under `hmda.national` in `configs/catalog.yaml` after checking its header and an extract against the sample counties (see [operations](../operations.md#hmda-national-files)) |
| Connecticut | Legacy counties (09001–09015) have no BLS series after 2022; PEP and ACS use planning regions (09110–09190) from 2022 | No splice. Values keep their own geography vintage; an approved crosswalk is still pending |
| Metros not in OMB 2023 | FHFA and older IRS files use retired MSA codes | Excluded, not remapped; counted in each build's `build.json` |

## Refresh

`configs/refresh.yaml` refreshes BLS LAUS and FHFA HPI at most once every 24 hours (BLS and FHFA publish monthly).
Annual sources are refreshed on demand with `--source`. See [operations](../operations.md).
