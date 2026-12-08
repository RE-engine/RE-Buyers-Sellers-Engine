# Commercial data: cost-benefit assessment (2026-12-07)

Nothing has been purchased, subscribed to or agreed. Each option needs the owner's written approval and a licence review
before any money is spent.

Prices appear only where a publisher states them. Every other cell says "quote needed".

Benefit is uncovered population from configs/jurisdiction_registry.yaml, PEP July 2025. Population is a proxy for value.
HMDA purchase loans would rank the options the same way.

| Option | Reach | Stated price | Evidence level | Licence questions | Value |
|---|---|---|---|---|---|
| Maricopa County Assessor sales affidavits (ST42025) | 1 county, 4.7 M (Arizona 7.6 M) | $400 (registry, 2026-12-07) | transaction_records | Does the licence allow publishing aggregate statistics commercially? | Highest population per dollar of any priced option. Ask first whether statistics-only use is free (request 16). |
| Clark County NV Assessor AOSales | 1 county, 2.4 M (73% of Nevada) | Assessor fee schedule; quote needed | transaction_records, from about 1994 | Commercial use of derived statistics? | High. Weekly full replacements fit the incremental refresh. |
| California county assessor data sales (e.g. Fresno) | county by county; California 39.4 M | quote needed per county | transaction_records | Each county's terms differ | Large in total, but needs many contracts and adapters. Start with the largest counties only if the owner approves. |
| Georgia GSCCCA PT-61 index | statewide, 11.3 M | subscription; quote needed | transaction_records from 1990 | Subscriber terms on resale and derived works | High: one contract and one adapter for a whole state. |
| National aggregators (ATTOM, CoreLogic, First American DataTree) | nationwide | quote needed | Mixed: recorded and modeled | Redistribution and derived-data clauses; must keep recorded sales apart from AVMs | Broadest. Costly, and their modeled values must never be shown as sales. |
| Parcel resellers (Regrid, ReportAll) | parcel geometry; ReportAll lists Jefferson AL at $300 and New Castle DE at $200 | per county, as listed | latest_sale_records at most; sale fields unverified | Reseller licence; how fresh the sale fields are | Low: parcels with at most a last sale. Not a substitute for recorder data. |
| MLS feeds (listing and closed sales) | by market | membership or licence; quote needed | asking prices and MLS-reported closes | MLS rules usually forbid redistribution | Covers nondisclosure states (Texas 31.7 M), but MLS closes must be labelled as such, not as recorded prices. |

## Recommendation (pending owner decision)

1. Send the no-fee permission requests first (docs/nationwide/permission-requests.md). Indiana, Iowa, Kentucky and
   Arkansas together cover about 17.9 M people and may cost nothing.
2. If the owner approves spending, start with Maricopa ($400). Then get quotes from Clark County and GSCCCA. These
   three cover about 18.4 M people.
3. Defer the national aggregators and MLS until the free and low-cost paths are exhausted. Their licence terms would
   need legal review.

The Indiana, Iowa, Kentucky and Arkansas figures are the registry's state populations: 7.0 + 3.2 + 4.6 + 3.1 M.
