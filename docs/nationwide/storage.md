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

## Build performance (v8, snapshot `snap-5d94e2836bf3e0e7`)

| Measure | Value |
|---|---|
| Wall time | 900 s (core transforms 176 s, load 56 s, small-area store 643 s, registry 18 s); forecasts 19 s, segments 4 s |
| Peak resident memory | 1.60 GB (DuckDB limit 1 GB per connection) |
| Core observations | 9,385,433 |
| Small-area observations | 63,802,499 (tract 24.4M, block group 24.3M, county subdivision 4.3M, place 4.0M, ZCTA 3.9M, ZIP 1.9M, permit office 0.7M, micro 0.13M, ZIP3 0.11M) |
| Coverage registry series | 2,212 |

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
