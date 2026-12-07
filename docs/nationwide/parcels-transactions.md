# Parcels, transactions, listings and rents: contracts and gates (2026-12-07)

**Status.** Nothing in this page is integrated. No nationwide parcel, deed or listing dataset is available at $0
under terms that allow this engine to use it, and the owner has not authorized any paid or restricted source. What
exists is the infrastructure an authorized source would plug into:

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

Planned outputs, once a source is authorized: median sale price, quartiles, sales count and volume, price per square
foot, turnover (sales / housing units from ACS, same vintage), year-over-year change of the median, and sales
density per square mile (Gazetteer land area).

## Sources considered

| Source | Category | Status | Why |
|---|---|---|---|
| Regrid nationwide parcels | D | gated (N2) | paid licence; free tiers do not permit bulk use here |
| ATTOM, CoreLogic/Cotality and similar | D | gated (N2) | paid; outside the $0 budget |
| County assessor and recorder open data | A–D by jurisdiction | gated (N3) | terms differ by county; many forbid resale or bulk use; each jurisdiction needs a terms review before an adapter is enabled |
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
