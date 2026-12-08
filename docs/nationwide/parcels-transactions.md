# Parcels, transactions, listings and rents: contracts and gates (2026-12-07)

**Status.** Twelve jurisdiction groups are integrated from their own open-data publications, each approved one at a time
under owner decision N3 after a terms review (quotes in `configs/property_sources.yaml`). No nationwide parcel or
deed dataset is used: none is available at $0 under terms that allow it, and the owner has not authorized a paid
source (N2). Record-level rows stay local (`serve_records: false`); only statistics are served.

## Integrated jurisdictions (transform version 12)

| Jurisdiction | Source (fetch) | Sale prices | Arm's-length typing | History | Geography |
|---|---|---|---|---|---|
| District of Columbia | OTR sales and residential CAMA (ArcGIS REST) | recorded | `QUALIFIED` Q / U | full, 2000 on | state, county (no tract field); residential = the residential CAMA file (single-family and row houses: condominiums are not in it) |
| New York City | DOF annualized and rolling sales (Socrata); DCP PLUTO tax lots | recorded | none documented: `unknown` | full, 2000 on | county, tract (2020) |
| Maryland | SDAT statewide parcel layer, last transfer (ArcGIS REST, MD iMAP) | recorded (`CONSIDR1`) | `CONVEY1` meaning not documented in reach: `unknown` | last sale per parcel | state, county, tract |
| New Jersey | MOD-IV composite parcels (ArcGIS REST, NJOGIS) | recorded (`SALE_PRICE`) | `SALES_CODE` not documented in reach: `unknown` | last sale per parcel | state, county |
| Florida | DOR Sale Data Files, 67 county zips (file download) | recorded (`SALE_PRC`) | DOR `QUAL_CD`: 01–06 arm's length, 11–43 non-market, 98/99 unknown | roll year's sales, month precision | state, county |
| Cook County, IL | Assessor sales and parcel universe (Socrata) | recorded | Assessor sale filters (deed type, under $10,000, repeat within 365 days): non-market; else unknown | full, 2000 on | county, tract (2020) |
| Allegheny County, PA | OPA sales and assessments (WPRDC CKAN, CC0) | recorded | `SALECODE` 0 arm's length, H multi-parcel, invalid-sale codes non-market | full, 2000 on | county |
| Massachusetts | MassGIS Level 3 parcels, 351 towns (ArcGIS REST, public domain) | recorded (last sale) | none: `unknown` | last sale per parcel | state, county |
| King County, WA | Assessor sales layer (ArcGIS REST), statistics only (category B) | recorded | none: `unknown`; one excise affidavit on several parcels is multi-parcel | rolling three-year window, complete years only | county |
| Minneapolis-St. Paul (7 counties) | MetroGIS regional parcel points 2025 (ArcGIS REST, public domain) | recorded (last sale) | none: `unknown`; homes by land-use keyword | last sale per parcel | county |
| Connecticut | OPM real estate sales, 169 towns (data.ct.gov Socrata, public domain) | recorded, $2,000 or more | OPM non-use codes about the transfer: non-market; assessment-only codes (07, 26, 27, 28) and blank: unknown; 17 (two towns) multi-parcel | full, by list year (Oct-Sep): complete calendar years 2007 on; a year missing a reporting town is flagged `incomplete_town_reporting` | state, planning region (county-equivalent since 2022) |
| Illinois outside Cook | Department of Revenue PTAX-203 transfer declarations (Socrata, public domain), declarative adapter | recorded (full consideration) | PTAX-203 line 10 check boxes (related parties, court order, REO, auction, relocation company, financial institution or government, ...) -> non-market; else unknown. More than one parcel or a split parcel: multi-parcel | full from 2014; each county from its e-filing onset (`county_filing_onset`) | county |
| Adams County, Colorado | Assessor Property Sales and Property Values (ArcGIS, CC BY 4.0), declarative adapter with a lookup join | recorded | Quitclaim, public trustee, sheriff, treasurer, death-certificate, affidavit, merger and court-order deed codes -> non-market; a sale of $500 or more whose documentary fee differs from price/10,000 by more than $1 -> non-market (unverified consideration); else unknown. A receipt on several accounts: multi-parcel. Residential = the account's current type | full; from its onset | county |

Only the listed columns are requested; a requested column that looks personal is refused before any request and a
payload whose header carries one is quarantined. Owner names, mailing addresses (the New Jersey ZIP fields are the
owner's mailing address and are not read) and contact fields never reach disk.

Open issues (documented, not worked around): the Maryland conveyance code `CONVEY1` and the New Jersey `SALES_CODE`
could not be matched to a published code list (the SDAT user guide link answered 404 on 2026-12-07), so those sales
are typed `unknown` and only the price rules exclude non-market transfers; Florida 2026 files leave the census block
empty (no Florida tract statistics); DeSoto County (FL) has only its preliminary 2026 roll posted.

Declarative adapter (v12). A `parse:` entry in `configs/property_sources.yaml` maps a source's columns onto the sale
schema: county (fixed or a name map), ids, date, price, residential codes, non-market flags or codes and multi-parcel
rules. `pipelines/property/sources.py` `generic_sales` reads it, so a new source needs configuration and a terms review,
not code. The specs' fingerprint is part of the property stage key. Candidates, checks and gaps for every state are in
`configs/jurisdiction_registry.yaml` ([roadmap](coverage-roadmap.md)).

Gated: Philadelphia OPA (category D: "Commercial use is prohibited without the prior written permission of the
City"). Candidates not integrated (terms not yet reviewed, or smaller than the groups above): Detroit and St. Louis
city sales, Arlington County (VA) sale history, Vermont, North Carolina, Montana, Wisconsin, Virginia, Delaware,
Indiana, Hawaii, Arkansas and West Virginia statewide parcel layers (mostly assessments without sale prices).
Lancaster County (PA) sells its sales file ($300; not bought, N2). Texas and Utah are non-disclosure states (no sale
prices); California assessor rolls carry no sale price. Each candidate needs its own terms review.

| Piece | Where | Tested |
|---|---|---|
| Jurisdiction-aware parcel key, parcel and transaction records, licence metadata | `pipelines/property/schema.py` | `backend/tests/test_property.py` |
| Refusal of owner names, addresses and contact fields at the record boundary | `refuse_personal_fields` | yes |
| Transaction cleaning (corrections, duplicates, nominal, non-market, multi-parcel, delayed recording) | `pipelines/property/transactions.py` | yes |
| Area statistics with a minimum sample (30 sales; 30 with building area for price per sq ft) | `area_statistics` | yes |
| Source gate: nothing runs unless `approved: true` | `configs/property_sources.yaml`, `pipelines/property/adapters.py` | yes |

## Parcel schema

Key: `(state_fips, county_fips, jurisdiction, parcel_id)`. Parcel IDs are text as published (leading zeros,
dashes) and are unique only inside their assessing jurisdiction; `ParcelKey.uid` is `county:jurisdiction:id`.

Fields: coordinates, geometry (WKB), land area, property class (source code; mapping to a common class is a
separate, documented table, never inferred), building area, year built, assessed value and year, tax amount and
year, other characteristics, source licence (source, terms URL, category, redistribution, retrieval date),
effective date, publication date and quality flags.

Never stored: owner, grantor/grantee, buyer/seller names, mailing or owner addresses, phone, e-mail, taxpayer
names (`FORBIDDEN_FIELDS`). An adapter must drop them before building records; the schema raises if they arrive.

## Transaction schema and statistics

`TransactionRecord`: document id (scoped by county), parcel keys (several for multi-parcel sales), transaction
and recorded dates, sale price (`None` where undisclosed, as in non-disclosure states such as Texas and Utah),
property type, deed type, transfer type from the source's own code (`arms_length`, `non_market`, `unknown`),
`supersedes` for corrections, building area, licence and flags.

Cleaning is ordered and every step is counted (`clean().counts`). Price statistics use single-parcel, priced,
non-nominal (at least $1,000), not-non-market sales only. A median, quartiles or price per square foot is published
only from 30 or more qualifying sales; otherwise null with `below_display_threshold`. Assessed values, appraisals
(FHFA UAD) and model estimates are separate metrics and are never substituted for a sale price.

Published (pipelines/property/build.py): usable residential sales count, median and 10th/25th/75th/90th percentile
price, median price per square foot (where building area exists), turnover (sales in the latest complete year /
residential parcels on the current roll; not NYC, where a condominium is one tax lot but many sold units), and the
parcel roll (residential parcels, median assessed value, year built, building area). Multi-parcel sales are found by
the recorded instrument where the source has one (Florida), else by one price on one date. Not yet published: sales
volume as a metric (served only in the summary route, from 30 sales), year-over-year change, sales density.

## Sources considered

| Source | Category | Status | Why |
|---|---|---|---|
| Regrid nationwide parcels | D | gated (N2) | paid licence; free tiers do not permit bulk use here |
| ATTOM, CoreLogic/Cotality and similar | D | gated (N2) | paid; outside the $0 budget |
| County assessor and recorder open data | A–D by jurisdiction | **5 integrated** (N3) | DC, NYC, Maryland, New Jersey, Florida after terms reviews (above); others need their own review |
| Statewide parcel layers (state GIS portals) | A–C by state | documented | geometry and assessment fields only, rarely sale prices; terms to verify per state |
| FHFA UAD aggregate statistics | A | **integrated** | appraisal aggregates down to the tract: a value signal, not transactions |
| HMDA purchase originations | A | integrated | loan counts, not sales; cash purchases absent |

Fragmentation is real: even with every free county source, coverage would be a patchwork, and the coverage registry
would show it as such. The engine never claims parcel or transaction completeness.

## Listings and inventory (Phase 7)

| Source | Category | Status | Terms as read |
|---|---|---|---|
| Realtor.com Economic Research | C | gated, adapter built (owner decision 18) | attribution requested; no licence for redistribution or commercial use |
| Redfin Data Center | D | gated (new decision N1) | "Data may be used for non-commercial purposes only, with attribution to Redfin." (downloads page, 2026-12-07). Terms of Use §2.3.3 bar redistribution, §2.3.5 bar automated crawling |
| Zillow Research | C until read | documented | research page refused automated fetch (HTTP 403) on 2026-12-07; terms must be read by a person |
| MLS / RESO Web API | D | documented | broker or vendor licence per MLS |
| Government inventory | — | none exists | Census HVS has vacancy, not listings |

Adapter contract for any listing source: monthly aggregate rows per area (active, new, pending listings, median
days on market, price-reduced share, median list price, months of supply where the source defines it) written as
observations with `observation_type: observed`, a `listing_based` flag and the source's restatement policy. The
existing Realtor.com transform (`pipelines/realtor/inventory.py`) is the reference implementation. No listing data
is scraped, and no restricted source is enabled without its decision.

## Rents (Phase 8)

Measures kept apart, each with its own metric and caveat:

| Measure | Metric | Source | Status |
|---|---|---|---|
| Existing tenants' gross rent | `acs_median_gross_rent` | ACS B25064 | integrated, every geography to block group |
| Existing tenants' contract rent | `acs_median_contract_rent` | ACS B25058 | **new**, same coverage |
| Rent burden | `acs_median_rent_to_income`, `acs_renter_cost_burden_share` | ACS B25071, B25070 | B25071 **new** |
| Rental vacancy | `acs_rental_vacancy_rate` | ACS B25004 + B25003 | **new** |
| Administrative benchmark | Fair Market Rents, Small Area FMRs | HUD | gated (owner decision 24, preserved) |
| Observed asking rents | — | Zillow ZORI, Realtor.com, Redfin | gated or unverified (above) |
| Subsidized rents | — | HUD Picture of Subsidized Households | documented only |

ACS rents are what current tenants pay, including long leases; they are not asking or market rents, and the API
says so on every rent metric.

**Declarative adapter, v13.** A `parse:` spec may name a `lookup` source (`role: lookup`, key and fields), joined by
key before typing, and a `fee_check` (a transfer tax or fee proportional to consideration). Adams County uses both:
the account type comes from Property Values; Colorado's documentary fee ($0.01 per $100) verifies the price. Of
771,850 rows, 351,433 are usable (340,587 residential); 2024 has 8,727 usable residential sales against 7,098 HMDA
purchase loans (ratio 1.23, within the 1.0-1.5 range of the other groups).

**Deduplication, v13.** Only the same record twice (same county, transaction id and parcel) is dropped as a duplicate
record; the same parcel, date and price under another transaction id is dropped as a duplicate sale; rows sharing a
transaction id across parcels are one instrument and are excluded as multi-parcel. The build fails if any record is
still repeated. Connecticut's town|list-year|serial ids were checked unique (1,188,996 rows), as were Illinois
declaration ids.
