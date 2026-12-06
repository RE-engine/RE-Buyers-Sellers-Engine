# Source inventory (PRD §6, 15 sources)

Recovery rerun (2026-11-30): the 2023 ACS 5-year B25003 bulk table contains paired tenure estimates and MOEs for the sample. The 2023 Loving HMDA CSV contains one loan. The publisher-listed One Year national CSV ZIP returned HTTP 200 and Content-Length 630,258,465 on HEAD; its contents remain unchecked. The IRS state files give Texas US-and-foreign inflow of 624,552 individuals and outflow of 441,206. Artifact URLs, sizes and payload hashes are in `configs/sources.yaml`. For 2018–2019, both IRS county files were retrieved and the Travis County totals were verified. Earlier run evidence below is retained for provenance.

Date: 2026-11-30. The evidence is in [feasibility.md §3](feasibility.md#3-original-worker-retrieval-results) and in the `evidence` blocks of [`configs/sources.yaml`](../../configs/sources.yaml). Status values:

- `verified`: a payload was retrieved and its schema inspected. At source level, every artifact the first-slice metrics need is verified. **Only IRS SOI (county 2021–2022 in/out files).**
- `unverified`: documented access is expected, but no usable payload was observed for the needed artifact. ACS and HMDA are here, with partial artifact evidence (see the Evidence column).
- `unavailable`: retrieval was attempted and returned no usable payload, and no bulk fallback was proven. This is used at **endpoint** level. The keyless ACS data endpoint returned a "Missing Key" page.
- `optional`: not needed for P0. Inventoried only.

Twelve sources were **not probed**. The original harness fetched five payloads.

The worker's six bounded probes (§3) all ended **curl exit 56, proxy CONNECT 403**: ACS API, ACS table-based summary-file listing, HMDA CSV, HMDA 2023 snapshot listing, IRS state file and IRS county HEAD. HTTP status codes, effective URLs after redirects, response headers, `Last-Modified` and terms pages were not captured for any source.

The cross-review agent reported further results that are **not reproduced here**. A 2026-11-30 re-probe of each URL by this worker was denied by the proxy (curl exit 56).

- **ACS summary file:** the 2023 `5YRData` directory listing shows a B25003 table file at about 26 MB. A bounded HEAD of that exact file failed DNS resolution (curl exit 6, HTTP `000`, 0 bytes), so the payload is **unchecked**.
- **HMDA 2023:** the snapshot page displayed no LAR download link. The 2023 publication index lists a **One Year** dataset, frozen **2025-05-19**, which the publisher identifies as the 2023 Data Browser release. No national artifact URL or size has been confirmed.

| # | Source | Role | Status | Evidence (2026-11-30) | Primary access | Bulk / fallback | Key | Geography (expected) | Cadence | Main caveats |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | ACS (1-yr, 5-yr) | First slice | unverified | B25003 group metadata **verified** (14 vars, labels `Estimate!!Total:`…, EA/MA annotations). Keyless data request **unavailable** (HTML "Missing Key"); `CENSUS_API_KEY` unset. B25003 bulk observations and paired MOEs verified. 2019–2023 release dated 2024-12-12 (reported) | Census Data API `api.census.gov/data/{yr}/acs/acs1\|acs5` | Summary files on `www2.census.gov/programs-surveys/acs/summary_file/` | Key observed as needed for data endpoint (keyless metadata worked) | nation, state, county, CBSA, place, tract (5-yr), BG (5-yr) | Annual | 1-yr only ≥65k pop; 2020 1-yr not released; MOE; special negative sentinel values; 5-yr windows overlap |
| 2 | Decennial Census | Optional (benchmarks) | optional | n/a (optional) | API `data/2020/dec/dhc`, `dec/pl` | `www2.census.gov` files | Optional | down to block | 10-yearly | 2020 differential privacy noise |
| 3 | Census PUMS | Optional (P2) | optional | n/a (optional) | API `data/{yr}/acs/acs1/pums` | CSV on `www2.census.gov` | Optional | state, PUMA only | Annual | Record-level microdata; not county/metro; "no personal records" policy needs owner ruling |
| 4 | HMDA | First slice | unverified | Aggregations JSON **verified** (Travis 2023: count 14538, sum 8.06505E9; `years` not echoed). Loving loan-level CSV verified; One Year national archive sized at 630,258,465 bytes. National contents unchecked. | FFIEC Data Browser API `ffiec.cfpb.gov/v2/data-browser-api/view/{csv,aggregations}` | Snapshot / one-year national LAR files (`ffiec.cfpb.gov/data-publication/`); pre-2018 at CFPB historic data | None | nation, state, county, MSA/MD, tract | Annual | Reporter thresholds; MD codes vs CBSA; income = applicant income (thousands); loan amount rounded to $10k midpoint; no cash buyers |
| 5 | AHS | Optional | optional | n/a (optional) | PUF downloads `census.gov/programs-surveys/ahs/data.html` | AHS table creator | None | nation, selected metros (rotating) | Biennial | Not county; metro sample rotates |
| 6 | CPS (ASEC / HVS) | Optional (homeownership P2) | optional | n/a (optional) | API `data/{yr}/cps/asec/mar` (microdata) | HVS tables (homeownership for largest MSAs) | Optional | nation, state, ~75 MSAs (HVS) | Monthly/annual | Small samples below state; HVS MSA definitions lag |
| 7 | IRS SOI Migration | First slice | verified | `countyinflow2122.csv` (4,482,703 B) and `countyoutflow2122.csv` (4,468,798 B) **verified**. Unpadded integer FIPS; `-1` suppression (5,826 / 6,292 rows); CT planning regions. Texas state totals from county rows are **partial** (177 / 174 of 254 counties); published Texas state totals verified independently; Austin metro conditional on verified CBSA membership | CSV `www.irs.gov/pub/irs-soi/{county,state}{in,out}flow{YY}{YY}.csv` | Same (bulk only) | None | state, county; metro must be derived (exact flows null when pooled rows prevent reconciliation) | Annual (≈2-yr lag) | Tax-filer universe; suppressed values `-1` (observed); other-flows rows 57/58/59; FIPS unpadded ints; filing-year pairs |
| 8 | FRED / ALFRED | Optional (context) | unverified | not probed; `FRED_API_KEY` unset | `api.stlouisfed.org/fred/series/observations` (`realtime_start/end` for vintages) | Series CSV download | Free key required for API | mostly national; some state/MSA | Varies | Third-party series (e.g. Freddie Mac PMMS) carry their own copyright/redistribution terms |
| 9 | BLS (LAUS, QCEW) | Expansion (six-source) | unverified | not probed | API v2 `api.bls.gov/publicAPI/v2/timeseries/data/` | QCEW open data CSV `data.bls.gov/cew/data/api/{yr}/{q}/area/{fips}.csv`; LAUS flat files | Optional free key (higher quota) | state, county, MSA | Monthly/quarterly | Annual benchmark revisions; QCEW disclosure suppression |
| 10 | FHFA HPI | Expansion (six-source) | unverified | not probed | CSV/XLSX downloads `fhfa.gov/data/hpi` | Same | None | nation, state, CBSA, county (annual, developmental), ZIP3/5 | Quarterly/annual | Index (not price levels); revisions each release; county series developmental |
| 11 | HUD (FMR, Income Limits, CHAS) | Optional (rents) | optional | n/a (optional) | HUD USER API (`huduser.gov/hudapi/public/...`) | XLSX downloads per year | Free token required for API | county, FMR area, metro (HUD-defined) | Annual | HUD FMR areas ≠ OMB CBSAs |
| 12 | BEA Regional | Optional (income) | optional | n/a (optional) | `apps.bea.gov/api/data` (Regional, e.g. CAINC1) | Interactive table CSV downloads | Free UserID required | state, county, MSA | Annual | Revisions; county-equivalent combinations (e.g. VA independent cities) |
| 13 | Building Permits Survey | Expansion (supply) | unverified | not probed | Text files `www2.census.gov/econ/bps/` (County, Place, Metro) | Same | None | county, place, CBSA | Monthly/annual | Imputation for non-respondents; permits ≠ completions |
| 14 | Population Estimates (PEP) | Expansion (six-source; denominators) | unverified | not probed | Dataset CSVs `www2.census.gov/programs-surveys/popest/datasets/` | Census API PEP endpoints (may not be updated for recent vintages; confirm) | None/optional | nation, state, county, CBSA, place | Annual (vintages) | Each vintage revises the whole series; components of change include migration |
| 15 | TIGER/Line & Cartographic Boundary | Infrastructure | unverified | not probed (needed for CBSA membership) | `www2.census.gov/geo/tiger/TIGER{yr}/` and `/GENZ{yr}/shp/` | Same | None | all | Annual | Vintage-specific; CT planning regions from 2022 |

## Six-source count (proposed — see decision 0001)

ACS, HMDA, IRS SOI, BLS, FHFA and Census Population Estimates. TIGER is infrastructure and does not count toward breadth. Separate Census programs count separately only if the owner agrees.

## Terms and publication evidence

This worker opened no terms page, user guide or release-notes page because the proxy denied them (curl exit 56). No `Last-Modified` header was captured. The cross-review agent opened the three first-slice documents below. Their findings are recorded as **reported**, with the details in `configs/sources.yaml`:

| Source | Document | Reported finding |
|---|---|---|
| ACS | [Census Data API terms of service](https://www.census.gov/data/developers/about/terms-of-service.html) | Attribution notice: "This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau." |
| ACS | [ACS 2024 updates](https://www.census.gov/programs-surveys/acs/news/updates/2024.html) | The 2019–2023 ACS 5-year estimates were released on **2024-12-12** |
| IRS SOI | [2021–2022 migration user guide](https://www.irs.gov/pub/irs-soi/2122inpublicmigdoc.pdf) | Gives the disclosure (suppression) rules. State totals must come from the **state files**, not from sums of county files. Recovery verified sections B and D: county-to-county minimum 20 returns, state-to-state minimum 10 |
| HMDA | [2023 publication index](https://ffiec.cfpb.gov/data-publication/2023) | One Year dataset, frozen 2025-05-19, = the 2023 Data Browser release |

Still **unverified**:

- **HMDA:** terms, i.e. public data disclosed under Regulation C.
- **IRS SOI:** reuse terms, beyond the user guide, for a U.S. government publication.
- **FRED API:** prohibits redistribution of some third-party series.
- **BLS, BEA and HUD:** keys or tokens require registration.

Record the observed URL and any attribution text verbatim before release.
