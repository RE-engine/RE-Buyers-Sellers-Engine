# 0002 Data infrastructure decisions (M1)

Date 2026-12-05. **Implemented; reversible technical decisions.** None of these changes the product scope in [0001](0001-release-scope.md), and its owner gates remain open.

## Point-in-time availability

- Each release records the official publication date when an official page confirms it (`published_at`, `publication_evidence`). It also records the server `Last-Modified` of the bytes held.
- The default `strict` policy makes a release available from the later of those two dates. The bytes held could not have been obtained before either date. A release with neither date has no availability and never satisfies an as-of cutoff.
- The `official` policy uses only the publication date. It exists for comparison, not as the default.
- Official ACS release dates were read on 2026-12-05 from the Census ACS news pages for 2019–2026.
- The 2020–2024 ACS 5-year release was dated 2026-01-29, as stated on the 2026 updates page, not the earlier scheduled date.
- The 2021–2025 5-year release was not published on 2026-12-05.
- PEP and IRS publish no machine-readable release dates, so they use `Last-Modified`.
  - PEP vintages 2016–2025 have March or April dates in the year after each vintage.
  - Vintages 2011–2015 were re-posted in 2016. Under `strict` they become available only from 2016, which is conservative.
- FHFA revises its whole history each release, so only the current vintage can be retrieved.
  - Values carry the vintage availability, and `first_available_from` = period end + 63 days.
  - FHFA's 2026–2027 schedule on <https://www.fhfa.gov/data/hpi> shows lags of 54–62 days.
  - Backtests that use first-publication timing see revised values and must report `revised_vintage_values`.
- HMDA Data Browser extracts carry a generation-time `Last-Modified`, which is conservative. The official snapshot dates are not yet transcribed.

## Snapshots and ingestion

- **Incremental snapshots.** By default, promotion merges the selected releases into the current snapshot. It re-validates every release that ends up in the new snapshot, so a corrupted base artifact blocks promotion.
- **Snapshot identity.** The id is the hash of all release manifests, including metadata. A catalog metadata change produces a new snapshot, and repeating an ingest reproduces the same id.
- **Conditional requests.** A release whose stored copy has a `Last-Modified` date is fetched with `If-Modified-Since`. A 304 reuses the stored bytes only after re-hashing them. A corrupted stored copy is never reused and never overwritten.
- **Atomic batches.** A batch promotes only if every release in it validates. Quarantined releases stay on disk for inspection. This is how the 2018 prototype's suffix-style columns were caught: they were reported as schema drift before any parser support existed.

## Geography

- **Keys.** Keys are type + GEOID + vintage, so county 12420 and CBSA 12420 never collide.
  - County, state and nation vintages are `census`. Code changes are detected from GEOID sets in ACS 5-year and PEP (`series_breaks.parquet`).
  - Growth is computed only where the same code exists at both endpoints. The Connecticut 2022 renumbering therefore breaks every series without a crosswalk.
  - Boundary changes that keep a code are not detectable this way. They come from the Census substantial-changes list (2010s and January 2020 pages, read 2026-12-05), stored in `configs/geography_changes.yaml`.
  - That list gives four 2013 changes: 51019, 02195, 02198 and 02105. Each first appears in PEP vintage 2014 in the data.
  - The build adds them to `series_breaks` as `boundary_changed` (family `census_change_list`). Population forecast cases across them are break cases.
  - The list has no entries after January 2020, and Connecticut's 2022 change altered the codes. ACS 5-year growth compares the 2015–2019 and 2020–2024 windows, both after 2013, so no current growth figure crosses one of these changes.
- **Metro vintages.** Metro vintage is the OMB delineation used by the source.
  - ACS 2023, 2024 and 2025 use `cbsa2023`, as the 2023 ACS geography-changes page shows the July 21, 2023 bulletin superseding March 6, 2020. ACS 2021 and 2022 use `cbsa2020`.
  - The 2018 and 2019 prototypes are `unverified` and are excluded from metro growth.
  - Metro growth requires the same verified vintage at both endpoints.
  - Metros derived from counties (PEP, IRS, HMDA) use the 2023 delineation and are flagged `delineation_2023_applied`.
- **Metro identification.** ACS geography lists leave MEMI blank for CBSAs, so a metro is identified by the official name suffix "Metro Area". FHFA MSAs are kept only when the FHFA title equals the 2023 OMB title. The 37 metropolitan divisions are excluded.
- **Crosswalks.** Crosswalks are implemented for additive metrics only, must preserve totals, and run only with explicit approval (`apply_crosswalk(..., approved=True)`). No crosswalk is approved or loaded.

## Metric methods

- **IRS metro net migration.** This is the sum of member-county nets.
  - A move between two member counties appears once in one member's inflow and once in another's outflow, so it cancels exactly. This holds whether the pair is disclosed, pooled or suppressed, as long as every member's published US-and-foreign totals exist.
  - The year-two matched base is the sum of member bases, as metrics.yaml requires. Foreign gross flows are external by definition and also sum exactly.
  - Gross domestic and total metro flows stay null (`unaggregatable`), as quality.yaml requires.
  - This revises the M0 coverage note that left Austin's net and rate null. That note applied the gross-flow rule to the net.
  - Reproduced values: Travis County 2021–2022 net −9,351 and filer rate −0.954%. Austin metro net is +18,016 in 2021–2022.
- **PEP metro and nation values** are sums of complete member counties or states. For all 387 complete metros, vintage 2025 metro populations match the Census published CBSA estimates exactly.
- **Open-ended ACS medians.** These are flagged `top_coded` or `bottom_coded` using the table-based summary-file codes: B19013 250001 and 2499, B25077 2000001 and 9999, plus 3000001 from the 2025 ACS. They block the price-to-income ratio.
  - **Checked against the data (2026-12-05).** Every release from 2018 through 2025 was checked. Income medians reach exactly 250001 and 2499 and never exceed them.
  - The 2025 1-year release publishes home values up to 2,894,800 as real values and codes Palo Alto Unified as 3000001. The top code therefore rose in 2025. Before this fix, that one value went unflagged and fed a price-to-income ratio of 13.6.
  - All of the about 76,000 published home-value medians are multiples of $100. Any home-value median off that grid is flagged `unrecognized_censoring_code` and also blocks the ratio, so a future change of code cannot pass silently.
- **HMDA.** Only aggregates are produced. Race, ethnicity and sex fields are never read.
  - Rows with Exempt or unknown values in a cohort filter are excluded and counted (`excluded_unknown_filters`).
  - Medians report `valid_n` and `eligible_n`.
  - Growth across 2020 and 2022 is flagged `threshold_change`.
- **Prototype releases.** The 2018 and 2019 table-based prototype releases are used for the 2018–2019 ACS 1-year values and the 2015–2019 5-year window. Every value from them carries `prototype_summary_file`, and their labels are `labels_unverified` because the prototype shells lack indentation.
