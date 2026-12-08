# Storage and performance ledger (2026-12-07)

Budget set by the owner for this machine: keep **at least 25 GiB free**, **at most 20 GiB of new persistent data**
and **at most 8 GiB of temporary processing storage**, shared by both agents. Check free space before every large
download or rebuild (`df -g .`). This file is the coordination record: add your own entries before using more.

## Free space

| When | Free |
|---|---|
| Start of the nationwide work | 53 GiB |
| Lowest during a build | 35 GiB (the build stopped for exceeding the temp budget); 43 GiB since the fix (sampled every 5 s) |
| After the v8 build, intermediate builds removed | 48 GiB |
| Lowest during the v9 build (sampled every 5 s) | 42.1 GiB |
| After the v9 build, forecasts and segments | 45 GiB |

## Persistent data added by the backend (raw files are content-addressed and kept)

| Data | Size |
|---|---|
| ACS 1- and 5-year, ten more tables | 310 MB |
| FHFA developmental HPIs (ZIP5, ZIP3, tract) | 139 MB |
| FHFA UAD aggregate statistics (national, state, county, tract) | 251 MB |
| Census Gazetteer 2024 and 2020 relationship files | 30 MB |
| Census BPS permit-office files, 2014–2025 | 35 MB |
| **Raw total** | **about 0.77 GB** |
| One processed build (`data/processed/<snap>/v8`: core, forecasts and segments 118 MB; small-area store 319 MB) | 437 MB |
| Property records, raw (transform v9): DC sales 4 MB and CAMA 2 MB, NYC sales 19 MB and PLUTO 12 MB, Maryland 52 MB, New Jersey 74 MB, Florida SDF 67 county zips 42 MB | 205 MB |
| Census new-home sales, construction and HVS workbooks | 1 MB |
| v9 build: core and forecasts 119 MB; property records and roll (`property_sales` 161 MB, `property_parcels` 80 MB, tract statistics 0.4 MB) | 360 MB |
| Stage cache (`data/cache/stages`): property 241 MB and small-area 318 MB, both **hardlinked** into the v9 build (and the small-area files into v8): no extra blocks | 0 MB extra |

Total new persistent data through v9: about 1.8 GB of the 20 GiB budget (raw 1.0 GB, builds v8 and v9 0.8 GB).

Transform v10 additions (2026-12-07):

| Data | Size |
|---|---|
| FHFA NMDB zipped CSVs (outstanding, performance, new originations) | 27 MB |
| FHFA conforming loan limits 2022-2027 (held twice, under `fhfa_conforming_loan_limits` before the id was aligned with the frontend's `fhfa_loan_limits`; the first copy is inert) | 2.4 MB |
| LEHD LODES8 WAC, 152 state-year files | 195 MB |
| v10 build `snap-86f9cfc35d75a373` (core observations 49 MB, LODES tract partition 3 MB; small-area and property files hardlinked from the stage cache) | about 125 MB unique |
| Intermediate v10 builds `snap-b5f0f6ff8890e35c` and `snap-97f497f632d502c4` (NMDB and loan limits before LODES; kept as built snapshots) | 177 MB |

Total new persistent data through v10: about 2.3 GB of the 20 GiB budget. Free disk after the v10 build: 38 GiB.

v11 (2026-12-07): raw property sources 263 MB (Cook 94 MB, MassGIS 112 MB, MetroGIS 23 MB, Connecticut 12 MB, Allegheny
20 MB, King 2 MB), LODES OD 2024 about 780 MB, FEMA NRI and CFPB MPT 2 MB; the v11 build 0.9 GB. The property stage
now builds its sales and parcel tables one jurisdiction group at a time, inserted in county order, so neither the
dedup windows nor the output sort exceed `SPILL_CAP` (the one-pass version failed at 3.7 GiB with about 10 million
sales). Total new persistent data through v11: about 4.2 GB of the 20 GiB budget. Free disk after the v11 build,
forecasts and segments: 36 GiB.

v12 (2026-12-07): Illinois PTAX-203 raw file 32 MB (1.52 million rows outside Cook); the v12 build, forecasts and
segments: 0.6 GB by free-disk difference (39.39 GB before the build, 38.76 GB after; the raw ingest came earlier).
The stage caches are hardlinked into the builds that use them: of 1.0 GB in data/cache/stages only about 21 MB is not
shared with a built snapshot, so pruning them would free almost nothing. Total new persistent data through v12: about
4.8 GB of the 20 GiB budget; 36 GiB free.

v13 (2026-12-07): Adams County raw files 14 MB (sales 10 MB, account types 4 MB). The v13 build of
snap-b7fce948a2a9c8ba was run twice (the second, with `--force`, replaced the first in place to apply the release
calendar; property and small-area stages came from cache): 0.6 GB not shared with other builds (`du` of
data/processed/snap-b7fce948a2a9c8ba). Feature panel 2.2 MB. Total new persistent data through v13: about 5.4 GB of
the 20 GiB budget; 35 GiB free.

v14 (2026-12-07): Sarpy County NE raw file 2.0MB. The v14 build of snap-588c3d291113130f (property stage recomputed,
small-area and LODES from cache; one build was stopped after its PEP stage and restarted to apply new release-calendar
dates, and it left no temporary files) takes 1.1 GB (`du` of data/processed/snap-588c3d291113130f, which counts
blocks shared with earlier builds). Feature exports 2.4 MB (training 2.2 MB, inference 0.2 MB). Total new persistent
data through v14: at most about 6.5 GB of the 20 GiB budget; 35 GiB free.

`data/` in this worktree is an APFS clone (`cp -cRp`) of the main checkout's data: unchanged files share blocks, so
`du` overstates what the clone costs. Not acquired, because of terms or size: nationwide parcels and deeds (hundreds
of GB, licensed), listing feeds, HMDA national for years other than 2024 (about 4.6 GB uncompressed each).

## Temporary storage during a build

| Stage | Peak (v6 build, before) | Peak (v7/v8, now) |
|---|---|---|
| Core load and sort (9.4M rows) | 13 GB and still rising (stopped) | under 1 GB |
| Small-area store (63.8M rows) | not measured | 3.7–4.8 GB |
| Coverage registry | — | 1.9 GB spill (was 4.7 GB) |

What keeps it bounded: gzip staging files, an on-disk DuckDB database (compressed) instead of an in-memory one that
spills whole, sorts run one leading-key chunk at a time (`copy_sorted`), the registry computed one geography type at a
time, and a hard `SPILL_CAP` of 4 GB per connection (`pipelines/common/sql.py`). The stages run one after another and
every temporary file is removed when the build finishes or fails.

## Build performance (v9, snapshot `snap-834d22e9340c2b55`)

| Measure | Value |
|---|---|
| Wall time | 438 s (was 900 s): core transforms 183 s, property stage 169 s, load 64 s, small-area store **reused from the stage cache (0.05 s, was 643 s)**, registry 21 s; forecasts and segments 23 s |
| Peak resident memory | 1.63 GB |
| Core observations | 9,434,019 (+48,586: Census new-home sales 13,174, construction 20,346, HVS 13,306, property state and county 1,760) |
| Small-area observations | 63,802,499 (unchanged, reused) + 171,718 property tract rows = 63,974,217 |
| Property records held locally | 8,478,520 sales read; 4,931,323 usable after cleaning (4,377,971 residential); 6,441,574 parcels |

Transform v10 (`snap-86f9cfc35d75a373`): 285 s in total. NMDB 5 s, loan limits 1 s, LODES stage 12 s (6.9 million
blocks summed with DuckDB; cached by input hashes like property), small-area and property stages reused.

### Reliability (transform v9)

- Stage cache: `pipelines/stages.py` keys an expensive stage by its code version and the sha256 of every input it
  reads; a build with the same inputs links the cached files instead of recomputing (v9 reused the v8 small-area
  store). A failed build resumes from its finished stages. Delete `data/cache/stages` to force a recompute.
- Progress: every stage prints `[build] <stage> started|done|reused|failed` to stderr and the build writes
  `data/metadata/build_progress.json` (status, stage, seconds, error): follow a build with a log watcher, not by
  polling for a marker file. The exit code is non-zero on failure and the failing stage is named.
- Ingest fetches hosts in parallel (up to 4, one request at a time per host). Paged query releases (ArcGIS, Socrata)
  retry each page a bounded number of times and check the row count against the server's; a release already held
  for the month is reused, so a rerun after a failure fetches only what is missing (the PLUTO count query answered
  503 four times on 2026-12-07; the rerun fetched only PLUTO).

## Build performance (v8, snapshot `snap-5d94e2836bf3e0e7`)

| Measure | Value |
|---|---|
| Wall time | 900 s (core transforms 176 s, load 56 s, small-area store 643 s, registry 18 s); forecasts 19 s, segments 4 s |
| Peak resident memory | 1.60 GB (DuckDB limit 1 GB per connection) |
| Core observations | 9,385,433 |
| Small-area observations | 63,802,499 (tract 24.4M, block group 24.3M, county subdivision 4.3M, place 4.0M, ZCTA 3.9M, ZIP 1.9M, permit office 0.7M, micro 0.13M, ZIP3 0.11M) |
| Coverage registry series | 2,212 |

## API performance (v9 additions, in-process, warm median of 3)

| Request | Median |
|---|---|
| `/parcels/status` | 208 ms |
| `/transactions/summary` state (Florida) / county (Manhattan) / tract | 52 / 22 / 82 ms |
| Region profile; region `census_new_homes_sold` observations | 14 / 29 ms |
| County ranking of `property_median_sale_price` (Florida) | 46 ms |
| Tract ranking of `property_median_sale_price` (New York) | 322 ms |

## API performance (v8, in-process, warm median of 3 after one cold call)

| Request | Median | Rows |
|---|---|---|
| `/small-areas/types` | 10 ms | 9 types |
| Tract / ZCTA / block group profile | 103 / 65 / 74 ms | 129 / 116 / 101 latest values |
| Name search (places), tracts in a county, nearest tracts | 27 / 16 / 12 ms | |
| Tract ranking, California / nationwide | 301 / 329 ms | of 8,188 / 78,827 |
| Block-group ranking in a county; ZIP5 HPI ranking | 264 / 277 ms | of 865 / 14,743 |
| Permit-office profile / Texas ranking | 41 / 141 ms | |
| Tract FHFA series; county UAD series | 102 / 12 ms | |
| Texas tract CSV export | 255 ms | |
| `/coverage/registry?geo_type=tract` | 13 ms | 58 series |

Rankings pin one release and one period through two subqueries; that costs about 100 ms over the earlier unpinned
query and is what keeps a ranking from mixing years.
