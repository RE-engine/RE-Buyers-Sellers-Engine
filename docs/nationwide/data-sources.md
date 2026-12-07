# Nationwide data discovery: the 20 target datasets (2026-12-07)

The machine-readable register is [`configs/source_registry.yaml`](../../configs/source_registry.yaml), served at
`GET /api/v1/coverage/sources`. Categories: **A** authorized, no credentials; **B** free credential; **C** needs an
owner or other authorization; **D** commercial licence; **E** unsuitable or unavailable. Terms are quoted only from
pages read in this pass; anything not read is marked *to verify*. Public accessibility is never treated as
commercial authorization. Earlier passes: [source inventory](../research/source-inventory.md),
[assessment](../research/data-source-assessment.md), [acquisition plans](../research/acquisition-plans.md).

| # | Target | Best legitimate source | Cat. | Status after this pass |
|---|---|---|---|---|
| 1 | Actual property transactions | Jurisdiction open data (N3); ATTOM/CoreLogic | A / D | **Integrated for DC, Florida, Maryland, New Jersey, New York City** (transform v9, [parcels](parcels-transactions.md)); paid nationwide sources gated (N2) |
| 2 | Purchase and sale prices | Same as 1; Census New Residential Sales (new homes only); Redfin (non-commercial) | A / D | **Recorded sale prices integrated for the five jurisdictions**; new-home prices for nation and regions (Census SOC); Redfin gated (N1). Proxies stay labelled: FHFA HPI, UAD appraised values, HMDA loan amounts, ACS values |
| 3 | Active inventory | Realtor.com research files | C | Gated, adapter built (decision 18) |
| 4 | MLS listing information | MLS / RESO Web API | D | Documented only |
| 5 | Days on market | Realtor.com, Redfin | C / D | Gated (18, N1) |
| 6 | Listing price reductions | Realtor.com, Redfin | C / D | Gated (18, N1) |
| 7 | Historical listing activity | Realtor.com (2016+) | C | Gated (18) |
| 8 | Parcel boundaries | Regrid; state GIS portals | D / A–C | Gated (N2); state layers documented, terms per state to verify |
| 9 | Property characteristics | FHFA UAD (aggregate), ACS (stock) | A | **Integrated**: ACS year built, structure type, household size to block group; UAD appraisal aggregates to tract (characteristic breakdowns not ingested) |
| 10 | Property assessments | County assessors | A–D | **Integrated as roll metrics** for DC (characteristics), Maryland, New Jersey and NYC PLUTO; never used as prices |
| 11 | Property taxes | ACS B25103 | A | Integrated (now to tract, ZCTA, place, county subdivision; not published for block groups) |
| 12 | Rental listings | Zillow ZORI, Realtor.com, Redfin | C / D | Gated or terms unverified |
| 13 | Rental benchmarks | HUD FMR / SAFMR | C | Gated (decision 24, preserved); ACS contract/gross rent, rent burden and rental vacancy integrated |
| 14 | ZIP / ZCTA demographics | ACS 5-year (ZCTA) | A | **Integrated**: 33,772 ZCTAs (2020-based) and 33,120 (2010-based); FHFA USPS ZIP indexes kept as a separate type |
| 15 | Census tract demographics | ACS 5-year | A | **Integrated**: 85,382 tracts (2020) and 74,001 (2010), block groups 242,297 / 220,333 |
| 16 | School attendance boundaries | NCES SABS (2015–16 only) | E | Rejected (decisions 16, 23) |
| 17 | Educational outcomes | State departments, EDFacts | C | Gated (D3) |
| 18 | Unrevised historical housing data | Own FHFA archive; ALFRED | A / B | Own archive accrues per release; ALFRED needs a free FRED key (owner action) |
| 19 | Corporate expansions and closures | SEC EDGAR, state WARN notices, company releases | A (EDGAR needs a contact User-Agent) | Existing 87-event research register unchanged and research-only; collection architecture documented |
| 20 | Construction and development | Census BPS; Census New Residential Construction | A | **Integrated**: starts, completions and units under construction (nation, regions, monthly), and BPS by county (monthly and annual) and by permit-issuing jurisdiction (annual 2014–2025, `permit_office`, linked to places and county subdivisions) |

## New Category A sources integrated in this pass

| Source | Files | Raw size | What it adds |
|---|---|---|---|
| ACS 5-year and 1-year, ten more tables | B25004, B25034, B25035, B25024, B25081, B25088, B25058, B25071, B25105, B25010 | 310 MB | vacancy status, rental and homeowner vacancy rates, housing age, structure type, mortgage status, owner costs, contract rent, rent burden, housing costs, household size |
| ACS small areas (no download) | the held 5-year files | 0 | micro areas, county subdivisions, places, ZCTAs, tracts, block groups |
| FHFA developmental HPIs | ZIP5 annual, ZIP3 quarterly, tract annual | 133 MB | repeat-sales appreciation for USPS ZIPs and 2020 tracts |
| FHFA UAD aggregate statistics | national, state, county, tract (Enterprise SF) | 256 MB | appraisal counts and appraised-value quartiles, contract-to-appraisal ratios |
| Census Gazetteer 2024 | tracts, ZCTAs, county subdivisions, places, counties, CBSAs | 6 MB | land and water area, internal points (density, nearest-area search) |
| Census 2020 relationship files | ZCTA–county, 2020–2010 tract | 26 MB | non-nesting ZCTAs, tract redraw overlaps |
| Census BPS permit-office files | annual 2014–2025, four regions | 37 MB | units authorized by city, town, township or unincorporated county area |

## Integrated in transform v9 (2026-12-07)

| Source | Raw size | What it adds |
|---|---|---|
| Property records: DC OTR, NYC DOF and DCP PLUTO, Maryland SDAT, New Jersey MOD-IV, Florida DOR SDF | 205 MB | recorded sale counts and price distributions (state, county, tract), price per sq ft, turnover, parcel roll characteristics and assessments; records stay local |
| Census New Residential Sales and Construction (workbooks) | 0.7 MB | new-home sales, for-sale inventory, months' supply, median and average new-home prices; starts, completions, under construction (nation, 4 regions) |
| Census HVS state tables | 0.3 MB | quarterly rental and homeowner vacancy and homeownership rates by state, 2005 on, with 90% margins |

Census rows carry no publication date, so under the strict availability policy they are available only from the
held file's Last-Modified date: as-of views before then show none of them (as with BPS county files).

Not integrated: Census SOMA (no machine-readable files on the tables page), CFPB mortgage performance and FEMA NRI
(both answer HTTP 403 to automated requests; not worked around), LEHD LODES (job flows, deferred), HVS 75-metro
tables (older metro delineations; a name-matched crosswalk would be needed).

## Blocked, with the owner action that unblocks each

| Decision | Unblocks | Action |
|---|---|---|
| 18 (existing) | Realtor.com inventory, days on market, price cuts | Written terms, or acceptance of local non-redistributed research use |
| 24 (existing) | HUD FMR and SAFMR | Approve the yearly files; page could not be fetched automatically this pass, so URLs are to verify |
| 7 (existing) | BLS LAUS for every county and metro | Register a free BLS key |
| N1 (new) | Redfin aggregates (sales, inventory, days on market) | Confirm the use is non-commercial, or obtain written permission |
| N2 (new) | Nationwide parcels or deeds | Approve a paid licence (outside the $0 budget) |
| N3 (new) | County open-data transactions | Approve jurisdictions one at a time after a terms review |
| N4 (new) | FRED/ALFRED vintages; HUD-USPS crosswalk; SEC EDGAR collection | Register free keys or a contact User-Agent |
