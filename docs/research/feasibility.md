# M0 feasibility report (Task 1)

Recovery rerun (2026-11-30): the 2023 ACS 5-year B25003 bulk table contains paired tenure estimates and MOEs for the sample. The 2023 Loving HMDA CSV contains one loan. The publisher-listed One Year national CSV ZIP returned HTTP 200 and Content-Length 630,258,465 on HEAD; its contents remain unchecked. The IRS state files give Texas US-and-foreign inflow of 624,552 individuals and outflow of 441,206. Artifact URLs, sizes and payload hashes are in `configs/sources.yaml`. Earlier run evidence below is retained for provenance.

Date: 2026-11-30. Status: **DRAFT. Partial retrieval evidence collected. M0 is open.** The remaining gates are in §7.

Companion files: [source inventory](source-inventory.md), [coverage matrix](coverage.csv), [scope decision 0001](../decisions/0001-release-scope.md), [`configs/sources.yaml`](../../configs/sources.yaml), [`configs/metrics.yaml`](../../configs/metrics.yaml), [`configs/quality.yaml`](../../configs/quality.yaml).

## 1. Original worker evidence

| What | Result |
|---|---|
| Payloads observed | 5 URLs fetched by the run harness (its retrieval log reports no failures). Their bytes and SHA-256 are in §3. |
| Direct HTTPS probes from the worker | Six bounded probes (`--connect-timeout 15 --max-time 60`, HEAD where marked in §3) to `api.census.gov`, `www2.census.gov`, `ffiec.cfpb.gov` and `www.irs.gov`. All six **denied by the proxy**: curl exit 56 `CONNECT tunnel failed, response 403`, `http_code` 000, 0 bytes. |
| Cross-review probes (reported by the other agent, not reproduced here) | ACS [`5YRData` listing](https://www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/5YRData/): lists a **B25003 table file of about 26 MB**. A bounded HEAD of that exact file **failed DNS** (curl exit 6, HTTP `000`, 0 bytes), so the payload is unchecked. HMDA snapshot page: **no LAR download link**. The HMDA [2023 publication index](https://ffiec.cfpb.gov/data-publication/2023) lists a **One Year** dataset, frozen **2025-05-19**, identified as the [2023 Data Browser](https://ffiec.cfpb.gov/data-browser/data/2023) release. Its artifact URL and size are unconfirmed. |
| Worker re-probes of the reported pages (2026-11-30) | All seven were **denied by the proxy** (curl exit 56, `http_code` 000, 0 bytes): the `5YRData` listing, Census terms, ACS 2024 updates, IRS user guide PDF, HMDA publication index, 2023 Data Browser page and the ACS API. PyPI was also denied. |
| HTTP status, headers, `Content-Length`, `Last-Modified`, effective URL after redirects | **Not captured for any payload.** Recorded as `null` (unchecked). The request URL and the effective URL are recorded separately. Effective URL stays `null` unless curl reports it after a completed connection. |
| Terms / user guides / release notes | **Reported by cross-review, not reproduced here.** [Census API terms](https://www.census.gov/data/developers/about/terms-of-service.html): attribution / non-endorsement notice. [ACS 2024 updates](https://www.census.gov/programs-surveys/acs/news/updates/2024.html): 2019–2023 5-year estimates released **2024-12-12**. [IRS 2021–2022 user guide](https://www.irs.gov/pub/irs-soi/2122inpublicmigdoc.pdf): gives the disclosure rules and requires **state files for state totals**. Numeric thresholds were not transcribed. HMDA terms: not observed. **Verification note (2026-12-02):** [Census API terms](https://www.census.gov/data/developers/about/terms-of-service.html) call for a prominent application notice attributing the API and stating that the Census Bureau does not endorse or certify the product. [ACS 2024 updates](https://www.census.gov/programs-surveys/acs/news/updates/2024.html) confirm that Census released the 2019–2023 ACS five-year estimates on December 12, 2024. [CFPB's 2023 HMDA release announcement](https://www.consumerfinance.gov/archive/newsroom/2023-hmda-data-on-mortgage-lending-now-available/) describes the public 2023 HMDA loan-level release as modified to protect consumer privacy (the terms checklist item remains open for any separate HMDA terms of use). |
| Credentials | `CENSUS_API_KEY`, `FRED_API_KEY`, `BLS_API_KEY`, `BEA_API_KEY`, `HUD_API_TOKEN`: all **unset** (presence checked, values never printed). |
| Publisher bulk fallbacks | **Attempted, unavailable.** ACS summary file: the B25003 file is listed at ~26 MB, but its HEAD failed DNS in cross-review and was denied by the proxy here, so the payload is unchecked. HMDA 2023 snapshot: no LAR link. HMDA 2023 One Year: the publication path and the 2025-05-19 freeze are reported, but no artifact URL or size. IRS state files: proxy denied. **BLOCKED:** the exact HMDA snapshot / One Year LAR artifact URL and size, and a usable loan-level payload, are missing. The repository has no local substitute (`git ls-files` holds only configs and docs). No guessed URL is used. |
| Twelve non-first-slice sources | Not probed. |

Source-level outcome: **IRS SOI verified** (county 2021–2022; state totals partial and provisional; metro conditional). **ACS unverified**: metadata verified, but the keyless data endpoint is unavailable. **HMDA unverified**: aggregations verified, but loan-level and bulk data were not observed. All other sources are unverified or optional.

## 2. Reproducible retrieval protocol (to rerun with network + key)

Rules: read-only GET/HEAD only. Use one bounded request per source family plus metadata. Never print or commit key values. Store downloads outside Git under `data/raw/m0/<source>/<timestamp>/`, one new empty directory per download. Downloads are untrusted data: never execute them and parse them only with `python3 -I`. Size limit: `--max-filesize 200000000` for API/sample files. Bulk national files must be HEAD-sized first and stay under the disk budget in §4.3.

```bash
for v in CENSUS_API_KEY FRED_API_KEY BLS_API_KEY BEA_API_KEY HUD_API_TOKEN; do
  if [ -n "$(printenv "$v")" ]; then echo "$v=set"; else echo "$v=unset"; fi
done
TS=$(date -u +%Y%m%dT%H%M%SZ)
REDACT() { sed 's/key=[^&]*/key=REDACTED/g'; }
# Logs request URL and effective URL separately. curl's exit status is captured before redaction and returned.
CURL() { url=${@: -1}
  out=$(curl --fail-with-body --silent --show-error --location --proto =https --connect-timeout 15 --max-time 120 \
    --max-filesize 200000000 -w 'http=%{http_code} bytes=%{size_download} effective=%{url_effective}' "$@" 2>&1); rc=$?
  printf 'request=%s rc=%s %s\n' "$url" "$rc" "$out" | REDACT; return $rc; }
CURL_HEAD() { CURL -I "$@"; }   # same timeouts and logging for HEAD probes

# 1. ACS (data endpoint needs CENSUS_API_KEY; see §3). Key is appended from env and stripped from logs.
D=data/raw/m0/acs/$TS; mkdir -p "$D"
CURL -D "$D/h_county.txt" -o "$D/b25003_county.json" \
  "https://api.census.gov/data/2023/acs/acs5?get=NAME,B25003_001E,B25003_001M,B25003_002E,B25003_002M&for=county:453,301&in=state:48&key=$CENSUS_API_KEY"
CURL -o "$D/b25003_cbsa.json" \
  "https://api.census.gov/data/2023/acs/acs5?get=NAME,B25003_001E&for=metropolitan%20statistical%20area/micropolitan%20statistical%20area:12420&key=$CENSUS_API_KEY"
CURL -o "$D/acs1_loving.json" \
  "https://api.census.gov/data/2023/acs/acs1?get=NAME,B25003_001E&for=county:301&in=state:48&key=$CENSUS_API_KEY" || echo "acs1 loving: non-success (expected)"
# Inspect the listing, then retrieve the exact linked table.
CURL -o "$D/listing.html" 'https://www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/5YRData/' &&
  grep -Fi 'href="acsdt5y2023-b25003.dat"' "$D/listing.html" &&
  CURL -o "$D/b25003.dat" 'https://www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/5YRData/acsdt5y2023-b25003.dat' &&
  head -n 2 "$D/b25003.dat"

# 2. HMDA loan-level sample + bulk artifact discovery (confirm URL on the publisher page before downloading)
D=data/raw/m0/hmda/$TS; mkdir -p "$D"
CURL -D "$D/h_csv.txt" -o "$D/lar_loving_2023.csv" \
  'https://ffiec.cfpb.gov/v2/data-browser-api/view/csv?years=2023&counties=48301&actions_taken=1&loan_purposes=1'
CURL -o "$D/snapshot_2023.html" 'https://ffiec.cfpb.gov/data-publication/snapshot-national-loan-level-dataset/2023'
CURL -o "$D/one_year.html" 'https://ffiec.cfpb.gov/data-publication/one-year-national-loan-level-dataset/2023'
# Inspect the rendered 2023 One Year LAR CSV link and compare with sources.yaml.
CURL_HEAD -o "$D/one_year_headers.txt" 'https://files.ffiec.cfpb.gov/static-data/one-year/2023/2023_public_lar_one_year_csv.zip'
# At 630258465 bytes the ZIP exceeds the 200 MB sample cap.

# 3. IRS headers (payloads already verified; capture status + Last-Modified) and state files
D=data/raw/m0/irs/$TS; mkdir -p "$D"
for f in countyinflow2122 countyoutflow2122 stateinflow2122 stateoutflow2122; do
  CURL_HEAD -o "$D/head_$f.txt" "https://www.irs.gov/pub/irs-soi/$f.csv"; done
for direction in in out; do
  f="state${direction}flow2122"
  CURL -D "$D/$f.headers" -o "$D/$f.csv" "https://www.irs.gov/pub/irs-soi/$f.csv" &&
    head -n 1 "$D/$f.csv" && grep '^48,96,' "$D/$f.csv"
done
shasum -a 256 data/raw/m0/*/"$TS"/*; wc -c data/raw/m0/*/"$TS"/*
```

Per retrieval, record: request URL with the key removed, UTC time, HTTP status, `Content-Length` and bytes on disk, SHA-256, `Last-Modified`, release label as published, header/first rows, terms URL as observed, and deviations.

## 3. Original worker retrieval results (2026-11-30)

Payloads were downloaded by the run harness at 2026-11-30T15:08:49–50 −08:00 (file mtime). HTTP status for every payload row: **not captured** (harness logged no failure). The Request column is the request URL. No effective URL was captured, so redirects are unknown.

| Source / artifact | Request | Outcome | Bytes | SHA-256 | Publication evidence | Schema vs expectation |
|---|---|---|---|---|---|---|
| ACS 5-yr 2023 group B25003 metadata | `api.census.gov/data/2023/acs/acs5/groups/B25003.json` | **verified** JSON | 201,526 | `d6b275be…3f05a003` | none (no release date in payload) | Matches: 14 variables, `B25003_001E/002E/003E` + `M` (int) + `EA/MA` annotations (string), `NAME`, `GEO_ID`. **Labels carry a trailing colon** on totals: `Estimate!!Total:`, `Estimate!!Total:!!Owner occupied` |
| ACS 5-yr 2023 data, Texas | `api.census.gov/data/2023/acs/acs5?get=NAME,B25003_001E&for=state:48` | **unavailable (keyless)**: HTML page titled "Missing Key" asking for an API key | 8,764 | `794e4815…94a4ff` | — | No data rows. `CENSUS_API_KEY` unset. Contradicts the draft assumption "low volume works without key" |
| ACS 5-yr 2023 data, Texas (worker re-probe) | same URL, timeouts as §2 | **unavailable**: curl exit 56, proxy CONNECT 403, `http_code` 000 | 0 | — | — | — |
| ACS table-based summary file 2023 5-yr (fallback) | HEAD `www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/5YRData/` | **listing reported**. Cross-review saw the B25003 table file **listed at ~26 MB**. Worker probe: curl exit 56 (proxy 403) | 0 | — | 2019–2023 release dated 2024-12-12 (reported, from the ACS 2024 updates page) | — |
| ACS B25003 table file (fallback payload) | HEAD of the exact listed B25003 file (filename not transcribed) | **unavailable**: cross-review curl exit 6 (**DNS resolution failed**), HTTP `000`, 0 bytes | 0 | — | — | **Payload unchecked**: schema, rows and hash unknown. Exact artifact URL not recorded |
| ACS 1-yr 2023 Loving; ACS CBSA 12420 | — | **not run** (key gate and proxy) | — | — | — | — |
| HMDA 2023 aggregations, Travis | `ffiec.cfpb.gov/v2/data-browser-api/view/aggregations?years=2023&counties=48453&actions_taken=1&loan_purposes=1` | **verified** JSON | 183 | `f6aed9db…8db94e` | none; `"servedFrom":"cache"` | `{"parameters":{"county":"48453",…},"aggregations":[{"count":14538,"sum":8.06505E9,…}]}`. **`years` not echoed**, so the release year is unconfirmed from the payload. `counties`→`county`. `sum` units unlabelled. GEOID returned as zero-padded string |
| HMDA 2023 loan-level CSV, Loving | `ffiec.cfpb.gov/v2/data-browser-api/view/csv?years=2023&counties=48301&actions_taken=1&loan_purposes=1` | **unavailable**: curl exit 56, proxy CONNECT 403 | 0 | — | — | Loan-level schema (fields `income`, `loan_amount`, `applicant_age`, `county_code`, …) **unverified** |
| HMDA 2023 national snapshot listing (fallback) | `ffiec.cfpb.gov/data-publication/snapshot-national-loan-level-dataset/2023` | **unavailable**: worker curl exit 56 (proxy 403). Cross-review saw the page with **no LAR download link** | 0 | — | — | **BLOCKED:** exact artifact URL, size and release label missing. No usable loan-level payload. No repository-local substitute |
| HMDA 2023 One Year (fallback) | `ffiec.cfpb.gov/data-publication/2023`; `ffiec.cfpb.gov/data-browser/data/2023` | **publication path reported**. Cross-review: One Year, frozen **2025-05-19**, = the 2023 Data Browser release. Worker probes: curl exit 56 (proxy 403) | 0 | — | Freeze date 2025-05-19 (reported) | Release identity for the Data Browser API with `years=2023` = `hmda/2023/one_year` (inferred). **National download BLOCKED** until the artifact URL and size are confirmed |
| IRS county inflow 2021–2022 | `www.irs.gov/pub/irs-soi/countyinflow2122.csv` | **verified** CSV | 4,482,703 (90,498 data rows) | `9c0778ed…02383f92` | filename `2122` only | Header `y2_statefips,y2_countyfips,y1_statefips,y1_countyfips,y1_state,y1_countyname,n1,n2,agi` |
| IRS county outflow 2021–2022 | `www.irs.gov/pub/irs-soi/countyoutflow2122.csv` | **verified** CSV | 4,468,798 (90,409 data rows) | `51b988a3…0535e4` | filename `2122` only | Header mirrors inflow with `y1`/`y2` swapped |
| IRS state inflow 2021–2022; county inflow headers | HEAD `www.irs.gov/pub/irs-soi/stateinflow2122.csv`, `…/countyinflow2122.csv` | **unavailable**: curl exit 56 (proxy 403). `Last-Modified` still uncaptured | 0 | — | — | State-file schema unverified. The user guide requires state files for state totals (reported) |
| IRS 2021–2022 user guide | `www.irs.gov/pub/irs-soi/2122inpublicmigdoc.pdf` | **reported** by cross-review: disclosure rules and the state-file requirement. Worker: curl exit 56 | 0 | — | — | Numeric thresholds not transcribed |
| IRS county 2018–2019 | IRS bulk CSVs `countyinflow1819` and `countyoutflow1819` | **verified** HTTP 200 | 4,268,559 / 4,275,091 | See source registry | Both Last-Modified headers dated 2021-05-25 | Destination first for inflow and origin first for outflow. Travis County totals reconcile to domestic plus foreign in both directions for n1 and n2. |
| IRS remaining selected years | — | **not run** | — | — | — | — |

Full hashes are in `configs/sources.yaml`.

**IRS schema facts observed (2021–2022 county files):**

- FIPS fields are **unpadded integers** (e.g. `9,110`; `1,1`). The loader must build string GEOIDs `SS`/`SSCCC`.
- **Summary rows:** `96` = US and Foreign total; `97/0` = US; `97/1` = Same State; `97/3` = Different State; `98` = Foreign.
- **Aggregate "other flows" rows:** `57` = Foreign other flows; `58` = Same State; `59/1..7` = Different State by region.
- **Non-migrant row:** the self-pair (origin = destination).
- **Suppression:** `-1` in all of `n1`, `n2` and `agi`. Rows with all three at `-1`: 5,826 inflow, 6,292 outflow (corrected from an earlier 5,857 / 6,326 miscount). Every row with any `-1` measure has all three. Separately, 31 inflow and 34 outflow rows carry legitimate negative AGI.
- **Coverage:** 3,144 destination geographies. No state-total rows are in the county files.
- **Connecticut:** the 2021–2022 files use planning regions `09110`–`09190`. The legacy counties `09001`–`09015` are absent.

## 4. Coverage demonstration, expansion and limits

### 4.1 Sample markets and observed coverage

All values come from the verified IRS 2021–2022 county files unless marked otherwise. The full matrix, including unverified rows, is in [coverage.csv](coverage.csv).

| Case | GEOID | Observed | Status |
|---|---|---|---|
| **State**: Texas | `48` | **Partial.** Sum of published county "Different State" (`97/3`) rows: inflow 324,605 returns over 177 of 254 counties; outflow 236,109 returns over 174 of 254 counties. Counties without that row are omitted, and county files can omit cells kept in state files | verified payload; partial sums only. state files independently establish Texas net +183,346 individuals |
| **County**: Travis, TX | `48453` | Inflow n1 = 56,148, n2 = 82,255. Outflow n1 = 55,825, n2 = 91,606. Non-migrants n1 = 476,605, n2 = 898,071 (identical in both files). HMDA 2023 aggregation count 14,538 | verified |
| **Metro**: Austin–Round Rock–San Marcos | CBSA `12420` | **CBSA membership verified** per [OMB Bulletin 23-01](https://bidenwhitehouse.archives.gov/wp-content/uploads/2023/07/OMB-Bulletin-23-01.pdf) (July 21, 2023): Bastrop (`48021`), Caldwell (`48055`), Hays (`48209`), Travis (`48453`), and Williamson (`48491`) counties (for reference, Dallas–Fort Worth CBSA `19100` contains Collin, Dallas, Denton, Ellis, Hunt, Kaufman, and Rockwall in division `19124`, and Johnson, Parker, Tarrant, and Wise in division `23104`). Every member has pooled `58` Same-State rows (in n1 3,047; out 2,995) that may hide intra-metro pairs. Under `quality.yaml` `irs_soi_migration.metro`, the **exact external flows, net and rate are therefore null**. Shown separately with coverage: visible external detail pairs, a **lower bound**, of inflow n1 59,645 / n2 93,610 and outflow n1 46,053 / n2 75,215. Diagnostic only, not for display: Σ member totals (in 109,025, out 94,660) − visible intra pairs (34,445 in both files) = 74,580 / 60,215 | verified county payload and CBSA membership; metro result conditional |
| **Missing coverage**: Loving, TX | `48301` | Only a non-migrant row (n1 = 21, n2 = 52) and three other-flows rows valued `-1`. **No 96/97/98 total rows** | verified absence (`not_published`); marked detail cells use `suppressed_by_source`. Inflow/outflow must be `null`, never 0 |
| **Boundary change**: CT | `09110` vs `09003` | Capitol Planning Region present (inflow n1 = 18,650; outflow 21,569). Hartford County `09003` absent | verified `not_published` for 09003 in 2021–2022 |
| Nation | `1` | Partial Σ of county Different-State returns: in 4,016,907 (2,822 of 3,144 rows), out 4,014,244 (2,790 of 3,144). Not a national migration total | partial, derived only |

The recovery checks verified B25003 for all seven 2019–2023 ACS5 sample geographies and one 2023 HMDA loan-level row for Loving. The coverage matrix distinguishes these samples from other years and products.

The following records the original worker checks unless identified as a recovery rerun. The recovery rerun passed both retained validation commands, checked all nine data payload sizes and hashes, and resolved metric and coverage references across 15 sources, 34 metrics, nine forecast decisions and 35 coverage rows (17 verified).

- **Supplied CSV check** (`python3`, stdlib): passes. Every `geography_id` is now a digit string. The three TIGER layer rows use `geography_type=nation`, `geography_id=1` and the new `coverage_scope` column (`all_counties_in_layer` / `all_cbsas_in_layer`). All other rows are `single_geography`.
- **Supplied YAML check:** passed in a clean virtual environment with the pinned PyYAML dependency in `requirements-dev.txt`.
- **Ad-hoc Ruby stdlib validator** (kept outside the repo). It checked:
  - 15 sources, with allowed statuses at source, access and evidence level.
  - Recorded attempt URLs use HTTPS and omit keys. The historical ACS file HEAD has a null request URL because the reviewer did not log it.
  - Verified artifacts carry a 64-hex SHA-256, an integer byte count and both `url` and `effective_url`. All five on-disk payloads match a recorded hash and size.
  - Every CSV `source_id` resolves to a source.
  - GEOID patterns by type (`1` / `SS` / `SSCCC`), and `09110` is kept as text.
  - Release and vintage formats.
  - Every verified row has an observed value and a resolvable `evidence_ref`.
  - Verified state, county and metro rows exist, and a verified missing-coverage case (Loving totals `not_published`; Hartford `not_published`).
  - Texas is labelled partial/provisional, and Austin is `partial_from_counties`.
- **Original worker result: OK** (35 rows, 8 then verified, 15 sources). Mutation tests were each rejected:
  - unpadded `9110`
  - TIGER `all` GEOID
  - unknown `source_id`
  - Texas without the `partial` label
  - Austin without the conditional status

  The curl wrapper in §2 returned exit 56 through redaction, and it redacted `key=`.

### 4.2 Releases and national expansion (proposed)

| Source | Proposed releases | Verified so far |
|---|---|---|
| ACS 5-year | 2014–2018, 2019–2023 | metadata 2019–2023 B25003 only |
| ACS 1-year | 2017, 2018, 2019, 2021, 2022, 2023 (2020 explicit gap) | none |
| HMDA | 2018–2023 (one schema since the 2018 Reg C revision) | 2023 aggregation (year not echoed) |
| IRS SOI | 2018–2019 … 2021–2022 county pairs | 2018–2019 and 2021–2022 county payloads; see coverage matrix for sampled geographies |
| Population Estimates | Vintage 2023 + 2010–2020 intercensal | none |
| Cartographic boundaries | 2018, 2021, 2023 (500k) | none |

After M1, national expansion covers:

- All states.
- All counties and county-equivalents for each vintage. IRS 2021–2022 covers 3,144 destination geographies.
- All Metropolitan Statistical Areas in the 2023 OMB delineation, with micropolitan areas excluded unless the owner decides otherwise.

Each metric publishes an exclusion list, for example:

- ACS 1-year below 65,000 population.
- IRS geographies without total rows, as with Loving.
- IRS pair flows marked `-1`.

CBSA membership must come from a verified delineation file (TIGER CBSA or the OMB list), not from prior knowledge.

### 4.3 Hardware and disk (measured where the sandbox allowed)

| Item | Observed |
|---|---|
| Architecture / OS | arm64, macOS (Darwin 25.2.0) |
| RAM, CPU count | **not measured**: `sysctl` denied in the sandbox ("Operation not permitted") |
| Free disk on the data volume | **4.7 GiB free of 228 GiB (98% used)** (`df -k`: 4,908,308 KiB available) |
| IRS cost | ≈ 8.95 MB per year (county in + out). Four years ≈ 36 MB |
| ACS table-based summary file | 26878591 bytes for the 2019–2023 B25003 table. |
| HMDA national LAR | 630,258,465 bytes compressed (2023 One Year CSV, publisher HEAD); extraction and working space unmeasured. |

Proposed envelope (owner decision #2):

- Serving memory < 4 GB (PRD).
- First-slice raw + processed data < 2 GB.
- Keep ≥ 2 GiB free headroom.

Use bounded county samples until national processing space is measured. National multi-year LAR files are **blocked on disk** until the owner frees space or declares another volume and the working-space requirement is measured. Every benchmark must record CPU, RAM, free disk and OS.

## 5. Metric definitions and cross-review of `metrics.yaml` / `quality.yaml`

The following records the original cross-review and subsequent resolutions. This review was refreshed against the **integrated** configs (`quality.yaml` is identical to this worktree's copy). At the time of that review, two metric fixes were recorded: `acs_owner_age_distribution.universe` is now owner-occupied, and `housing_turnover` is `priority: conditional`, `horizons_years: [1, 2, 3]`, `no_go`.

| # | Topic | Integrated state | Verdict |
|---|---|---|---|
| R1 | IRS aggregate rows 57/58/59, non-migrant self-pair | `quality.yaml` `row_rules.other_rows` / `nonmigrants` keep summaries, pooled categories and detail mutually exclusive | **Resolved** |
| R2 | Suppression and absent totals | `suppressed_marker: -1`. `missing_total`: absent total → null, `suppressed_by_source` only if disclosure is indicated, else `not_published`. Loving totals use `not_published`; only marked detail cells use `suppressed_by_source` | **Resolved** |
| R3 | Metro method | `quality.yaml` `metro`: exact flow and dependent net/rate are null when pooled flows prevent reconciliation; visible external counts may be shown as lower bounds. This report now follows that rule for Austin (§4.1) and withdraws the earlier "upper bound" value | **Resolved; report reconciled** |
| R4 | String GEOIDs | `code_widths {state: 2, county: 3}`. coverage.csv now passes the digit-string check | **Resolved** |
| R5 | ACS label punctuation | `conventions.acs_metadata` validates against release metadata. `expected_label_overrides` cover 2018. `acs_population`/`acs_housing_units` keep `Estimate!!Total` (no colon), which is plausible for single-cell tables but **unverified** (B01003/B25001 metadata not retrieved) | **Resolved** by the runtime check |
| R6 | HMDA aggregation scope | The Travis count is a sanity upper bound. Use the request year and documented dataset vintage for release identity. | **Resolved** |
| R7 | Filer denominator | `irs_year2_matched_individuals` = total inflow + nonmigrants (Travis 82,255 + 898,071 = 980,326; net −9,351; ≈ −0.954%) | **Resolved** |
| R8 | ACS EA/MA annotations | Kept | **Resolved** |
| R9 | `CENSUS_API_KEY` required | Recorded in `sources.yaml`. `.env.example` belongs to Task 2 | **Open (Task 2)** |
| R10 | Suppression `-1` row counts | The decision doc's 5,826 / 6,292 is correct. `sources.yaml` and §3 are corrected from 5,857 / 6,326 | **Resolved here** |
| R11 | IRS decoder | `quality.yaml` uses cp1252; `sources.yaml` now records that cp1252 decodes without error | **Aligned** |
| R12 | IRS disclosure | Recovery verified §§B and D of the 2021–2022 guide: county minimum 20 returns, state minimum 10. | **Resolved for 2021–2022** |
| R14 | ACS label normalisation (other agent's worktree) | `conventions.acs_metadata` strips a trailing colon per `!!` segment before comparison and drops `expected_label_overrides`. This is consistent with the observed 2023 labels `Estimate!!Total:` / `Estimate!!Total:!!Owner occupied` and with the 2018 no-colon form | **Accepted** |
| R15 | Metric `source` fields (other agent's worktree) | Every metric `source` resolves to a `sources.yaml` ID: `acs`, `hmda`, `irs_soi_migration`, `population_estimates` | **Accepted** |
| R13 | `population_growth` forecast | `metrics.yaml` says `provisional_go` (baseline evaluation only). §6 is aligned | **Aligned** |

## 6. Go/no-go (updated with 2026-11-30 evidence)

| Requirement / metric | Geography | Decision | Condition / reason |
|---|---|---|---|
| IRS inflow/outflow/net counts | county | **Go** (2021–2022 verified) | Zero-pad FIPS. `-1` → `suppressed_by_source`; missing totals → null per `quality.yaml`. Other years must be verified for schema |
| IRS state flows and net | state | **Go for Texas 2021–2022** | Use published state totals; county sums remain partial. |
| IRS metro flows | CBSA | **Conditional** | Needs a verified CBSA membership file. Exact flows, net and rate are null while pooled `58` rows prevent reconciliation (Austin). Only visible external lower bounds, with coverage, may be shown |
| IRS net migration rate, filer denominator | county (state/metro follow the rows above) | **Go** | Denominator observed. Label "tax-filer rate" |
| Net migration rate, Census population denominator | — | **Blocked: owner decision** | Mixed universe and period |
| ACS core tables | nation/state/county/metro | **Partial** | 2019–2023 B25003 sample verified via summary file. Other tables, ACS1 coverage and vintages remain open. |
| HMDA purchase originations and derived metrics | county/metro | **Conditional** | One Loving loan verified; apply all release-specific filters and verify geographic coverage. |
| HMDA nation/state from national bulk LAR | nation/state | **Blocked** | One Year ZIP 630,258,465 bytes compressed; national processing and disk budget pending. |
| Household growth, unit growth, demand pressure | ACS-supported geographies | **Conditional** (ACS key gate) | Net change only. No shortage claim |
| Turnover proxies (SEL-004) | — | **Go as proxies only** (ACS key gate) | Labeled "inferred/proxy" |
| Housing Turnover Potential Index | — | **No-go** | No observed turnover labels |
| Mortgage lock-in (SEL-006) | — | **No-go pending research** | Needs an outstanding-rate distribution source |
| Forecast: population growth 1–5y | state/county | **Provisional go** (baseline evaluation only, per `metrics.yaml`) | PEP not probed. Archived vintages needed for backtests |
| Forecast: household growth 1–5y | state; ≥65k counties/metros | **Conditional** | ACS key gate. 2020 gap. Small counties unavailable |
| Forecast: purchase origination growth 1–2y (P1) | county/metro | **Conditional** | ≈6 annual points. Threshold changes. Loan-level gate |
| Forecast: net migration 1–3y (P1) | state/county | **Conditional** | Only one IRS year verified. Needs ≥4 years in one schema. Evaluate against a naive baseline |
| Forecast: affordability, mobility, demand pressure (P1) | — | **Conditional** | ACS key gate. Short histories |
| Forecast: homeownership (P2) | — | **Deferred** | CPS/HVS not probed |
| Forecast: housing turnover | — | **No-go** | No labels |

Dependent work stops where the table says no-go or blocked. IRS county ingestion (Task 2) can start on the verified 2021–2022 files.

## 7. Remaining gates (M0 close-out)

- [x] IRS county 2021–2022 payloads verified; schema, suppression and CT geography recorded
- [x] ACS B25003 metadata verified; keyless data endpoint recorded `unavailable`
- [x] HMDA aggregations payload verified, with deviations recorded
- [x] Coverage matrix validated (string GEOIDs, `coverage_scope`; state partial, county, metro conditional, missing coverage); sources.yaml validated (15 sources)
- [ ] Capture outstanding publication headers and release metadata for the original harness artifacts.
- [ ] Verify outstanding ACS tables and releases via credentialed API or publisher summary files (2023 ACS1 Loving County absence verified via `https://www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/documentation/Geos20231YR.txt`: GEOID `0500000US48301` absent, Travis County positive control `0500000US48453` present; geography coverage only, table-level verification not inferred. 2023 ACS1 Travis County `0500000US48453` verified for eight tables via `https://www2.census.gov/programs-surveys/acs/summary_file/2023/table-based-SF/data/1YRData/`: `acsdt1y2023-b25003.dat` tenure total 608921 ± 4584, owner 317631 ± 7484, renter 291290 ± 7438; `acsdt1y2023-b11001.dat` total households 608921 ± 4584; `acsdt1y2023-b25001.dat` total housing units 644946 ± 413; `acsdt1y2023-b01003.dat` population 1334961 with raw MOE code `-555555555` indicating a controlled estimate with no numeric MOE per `https://www.census.gov/data/developers/data-sets/acs-1year/data-notes.html`; `acsdt1y2023-b25002.dat` total housing units 644946 ± 413, vacant units 36025 ± 4571; `acsdt1y2023-b19013.dat` median household income 97543 ± 4244 dollars; `acsdt1y2023-b25077.dat` median owner-occupied home value 569000 ± 13188 dollars; `acsdt1y2023-b07001.dat` population age one and over 1320664 ± 2390, mover components 033 117746 ± 9595, 049 57919 ± 5647, 065 41908 ± 7124, 081 15377 ± 3594. Verification covers these eight tables plus spot checks for five additional tables (`acsdt1y2023-b25007.dat`: 002 owner total 317631 ± 7484, 003 1986 ± 880; `acsdt1y2023-b25038.dat`: 002 owner subtotal 317631 ± 7484, 003 first owner leaf 57170 ± 4623, 009 renter subtotal 291290 ± 7438; `acsdt1y2023-b07013.dat`: 001 total 1294619 ± 2561, 005 716579 ± 18336, 006 359072 ± 18075; `acsdt1y2023-b25091.dat`: 001 owner total 317631 ± 7484, 008 16933 ± 2422, 023 816 ± 490; `acsdt1y2023-b25070.dat`: 001 renter total 291290 ± 7438, 007 26871 ± 3806, 011 11231 ± 2469). B25038 move-in-year mapping verified across 2023 ACS1 (`https://api.census.gov/data/2023/acs/acs1/groups/B25038.html`), 2019–2023 ACS5 (`https://api.census.gov/data/2023/acs/acs5/groups/B25038.html`), and 2014–2018 ACS5 (`https://api.census.gov/data/2018/acs/acs5/groups/B25038.html`): excluding grand total `001` and tenure subtotals `002` and `009`, owner leaves `003`–`008` and corresponding renter leaves `010`–`015` map in order to `2021 or later`, `2018–2020`, `2010–2017`, `2000–2009`, `1990–1999`, and `1989 or earlier` for 2023 ACS1 and 2019–2023 ACS5, and to `2017 or later`, `2015–2016`, `2010–2014`, `2000–2009`, `1990–1999`, and `1989 or earlier` for 2014–2018 ACS5; matching variable numbers do not prove matching bins, and matching bins alone do not establish comparability across products. Verified 2023 ACS1 category mappings (metadata only, distinct from the estimate spot checks above): B25007 (`https://api.census.gov/data/2023/acs/acs1/groups/B25007.html`) owner householder age uses leaves `003`–`011`, excluding subtotal `002` and renter rows; B07013 (`https://api.census.gov/data/2023/acs/acs1/groups/B07013.html`) owner/renter pairs are `005`/`006` for same house, `008`/`009` for moved within county, `011`/`012` for moved from another county in the same state, `014`/`015` for moved from another state, and `017`/`018` for moved from abroad; B25091 (`https://api.census.gov/data/2023/acs/acs1/groups/B25091.html`) owner cost burden at 30 percent or more uses `008`–`011` and `019`–`022` over computed-share rows `003`–`011` and `014`–`022`, excluding not-computed rows `012` and `023`; B25070 (`https://api.census.gov/data/2023/acs/acs1/groups/B25070.html`) renter burden uses `007`–`010` over computed-share rows `002`–`010`, excluding not-computed row `011`. Other leaf mappings, derived rates and margins of error, and other ACS tables and releases remain open).
- [x] HMDA Loving loan-level payload verified and One Year archive URL and compressed size confirmed. Full national processing awaits a disk budget.
- [x] **Delineation gate:** verified 2023 CBSA membership per [OMB Bulletin 23-01](https://bidenwhitehouse.archives.gov/wp-content/uploads/2023/07/OMB-Bulletin-23-01.pdf) (July 21, 2023): CBSA `12420` (Bastrop, Caldwell, Hays, Travis, Williamson) and CBSA `19100` (division `19124`: Collin, Dallas, Denton, Ellis, Hunt, Kaufman, Rockwall; division `23104`: Johnson, Parker, Tarrant, Wise)
- [ ] **Terms gate:** reproduce the cross-review findings and capture them verbatim: Census API attribution, ACS release date 2024-12-12; IRS guide §§B and D verified during recovery. Then open and record the HMDA terms
- [ ] **Hardware gate:** owner declares the target machine and disk budget. Measure RAM and processing headroom on the selected machine.
- [ ] HEAD probes for the 12 remaining sources, or an explicit `not_probed` (currently not probed)
- [x] Both IRS 2021–2022 state files retrieved and Texas state totals checked.
- [ ] R9 credential setup belongs to Task 2. Verify disclosure rules for other releases and obtain owner approval for first-slice definitions.
- [ ] Owner approves decision 0001, the sample markets and the hardware envelope
