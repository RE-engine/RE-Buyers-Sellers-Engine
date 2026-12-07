# Acquisition plans for the remaining data gaps (2026-12-06, final pass)

These are plans, not integrations. Nothing below has been fetched, registered or bought. Every plan stays within the
$0 budget and the existing gates: no individual records, no restricted source without owner approval, and no
fabricated outcome or premium. Terms marked *to verify* were not read in this pass. Owner decision numbers refer to
[owner-decision-matrix.md](../owner-decision-matrix.md).

All seven plans share the same acceptance gate:
- a catalog entry with a terms URL and an `approved` flag;
- a content-addressed raw download;
- a transform with label and schema checks;
- a `metrics.yaml` entry with universe, unit and caveat;
- tests, including censoring, suppression and series-break cases;
- a clean sweep;
- an availability date from a publication date (or a flagged retrieval date).

## 1. Direct property transactions (sale prices and counts)

- **Gap.** The engine has repeat-sales indexes (FHFA) and mortgage originations (HMDA), but no sale prices or counts.
  Cash sales are absent.
- **Free options:**
  - *County recorder and assessor files.* Parcel-level, with terms by county and often restricted resale. There is
    no national free set ([assessment](data-source-assessment.md)).
  - *Redfin Data Center* (aggregate sales and median sale price by county, metro and ZIP). Terms *to verify*. The
    S3 path returned 403 on 2026-12-06 ([market sources](market-data-sources.md)).
  - *Zillow Research* (ZHVI is a model-based value index, not transactions). Terms *to verify*.
- **Not considered:** ATTOM, CoreLogic and similar. Paid, and outside the $0 budget.
- **Plan:**
  1. Read the Redfin and Zillow terms pages; record the quoted terms in `licensing.md`.
  2. If the terms allow it, add the source with `approved: false` and a new owner decision, as was done for
     Realtor.com.
  3. Build the transform against a downloaded sample; serve only aggregates.
  4. Never ingest parcel or deed records (aggregate scope by design).
- **Blocked by:** terms review; owner approval for any commercial or redistribution use.
- **Effort:** low to medium per source once approved.

## 2. Housing inventory (active, new and pending listings)

- **Source:** Realtor.com Economic Research. Built and tested, `approved: false` (owner decision 18).
- **Alternatives:** Redfin and Zillow inventory series (terms *to verify*). FRED republishes some Realtor.com series;
  FRED's own terms say third-party series keep their owners' terms, so this is not a way around decision 18.
- **Plan:**
  1. Owner obtains written terms from Realtor.com, or accepts internal research use with attribution.
  2. Set `approved: true`.
  3. Run `scripts/ingest.py --source realtor_inventory`, then rebuild.
  4. Four index components become available; re-run the index validation as a new, pre-registered test, not
     against the exhausted holdout.
- **Blocked by:** decision 18.
- **Effort:** none in engineering.

## 3. Days on market

- **Source:** the same Realtor.com files (`rdc_median_days_on_market`, already defined). Redfin also publishes it
  (terms *to verify*).
- **Plan:** follows plan 2. There is no free public-sector source of days on market.
- **Blocked by:** decision 18.

## 4. HUD rental data

- **Fair Market Rents.** HUD, U.S. government work.
  - Yearly files need no account; the API needs a free token.
  - FMR areas are HUD-defined, not CBSAs.
  - FMRs are a 40th-percentile program standard, not market rents.
- **Small Area FMRs.** ZIP-level, for designated metros (*to verify* coverage per year).
- **Plan:**
  1. Owner decision 24 chooses the yearly files.
  2. Download FY2020 onward.
  3. Reuse the XLSX reader from the FHFA county transform.
  4. Map FMR areas to counties using the county and area codes in the HUD file.
  5. Serve at county level, with metros only where every member county is in one FMR area.
  6. Label it "HUD program rent standard".
- **Already covered:** what renters pay is now served from ACS B25064 (`acs_median_gross_rent`, final pass), with
  cap codes verified.
- **Blocked by:** decision 24.
- **Effort:** medium, mostly in the area mapping.

## 5. ZIP and ZCTA coverage

- **Facts** ([geography expansion](geography-expansion.md)):
  - ZIP codes are USPS routes, not areas.
  - ZCTAs are Census approximations, redrawn in 2020.
  - ACS publishes ZCTAs in 5-year tables only.
- **Sources:**
  - ACS 5-year summary files. Same files as today; the ZCTA summary level is in the same `.dat` tables.
  - Census 2020 ZCTA relationship files.
  - HUD-USPS crosswalk (free token, quarterly, address-weighted).
- **Plan:**
  1. Owner decision 25 chooses ZCTA as a level.
  2. Add the `zcta` geo type (key widths already exist in `pipelines/geography/keys.py`) and ZCTA rows from the
     5-year tables only.
  3. Allow no aggregation to counties: ZCTAs cross county lines.
  4. Label the level "ZCTA (approximates ZIP)" everywhere.
  5. Grade reliability always; many ZCTA CVs exceed 30%.
- **Blocked by:** decision 25. The HUD-USPS crosswalk also needs a token, which is an owner action.
- **Effort:** medium. Rows grow by about 33,800 geographies per 5-year metric: the 2020–2024 B25064 file has 33,772
  ZCTA rows (summary level 860; counted in this pass).

## 6. School attendance boundaries

- **Facts** ([investigation](school-attendance-boundaries.md)): the only national public set is the experimental
  2015–16 School Attendance Boundary Survey. Current boundaries come district by district, under varying terms.
- **Plan:** none while decisions 15 (D3), 16 and 23 stand. Attendance zones joined to home values are the school
  premium that the brief and decision 16 exclude, and they carry steering risk.
- If the owner and legal review ever change that, the first step is a terms review of district sources, not
  ingestion.
- **Blocked by:** decisions 16 and 23; legal review.

## 7. Historical FHFA vintages (real-time evaluation)

- **Need.** FHFA revises its whole history with each release, so the backtests are retrospective (decision 10).
  Real-time evaluation needs each past release as it was published.
- **Sources:**
  - **Our own archive.** Every distinct FHFA release fetched since 2026-12 is kept, so it accrues one vintage per
    release.
  - **ALFRED** (St. Louis Fed) keeps release-by-release vintages of FHFA series, with release dates from 2008. It
    covers selected series only, mainly national and state ([ALFRED FHFA source](https://alfred.stlouisfed.org/source?soid=36)).
    Metro coverage is *to verify*. The API needs a free FRED key, which is an owner action like the BLS key.
  - **FHFA's report archive.** News releases back to 2002 ([FHFA HPI reports](https://www.fhfa.gov/reports/house-price-index)).
    These are release documents, not complete back-data files: metro vintages are *to verify*.
- **Plan:**
  1. Keep accruing our own archive (no action).
  2. If the owner registers a FRED key, fetch the ALFRED vintages for the national and state purchase-only series.
     Add them as a separate `fhfa_vintage` source keyed by release date.
  3. Evaluate the existing forecasting method, unchanged, in real time on those vintages. Report the result
     whichever way it goes.
  4. Do not tune the method against it.
- **Blocked by:** a FRED key, for the ALFRED route. The archive route needs about a year of releases (late 2027).
- **Effort:** low to medium.

## Summary

| Area | Route | Cost | Blocker | Owner action |
|---|---|---|---|---|
| Transactions | Redfin or Zillow aggregates | $0 | Terms *to verify* | Terms review, new decision |
| Inventory | Realtor.com (built) | $0 | Decision 18 | Written terms or acceptance |
| Days on market | Realtor.com (built) | $0 | Decision 18 | As above |
| HUD rents | FMR yearly files | $0 | Decision 24 | Approve the file route |
| ZIP / ZCTA | ACS 5-year ZCTA | $0 | Decision 25 | Approve the level |
| Attendance boundaries | None | — | Decisions 16, 23; legal | None recommended |
| FHFA vintages | Own archive; ALFRED | $0 | FRED key (ALFRED) | Register a key, or wait |
