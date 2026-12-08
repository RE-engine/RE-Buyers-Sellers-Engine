# Publisher permission requests (drafts, 2026-12-07)

Status: drafts only. Nothing has been sent. Each request goes out from the owner, under the owner's name.
Until a publisher answers in writing:
- no source is approved;
- no file is ingested beyond what is already integrated.

The same base letter serves every publisher. The table below fills in each one's specifics.

## Base letter

> Subject: Terms for statistical use of [dataset]
>
> We build county- and metro-level housing-market statistics, such as counts of recorded sales, median prices and
> year-over-year changes, from public records. We would like to use [dataset] ([URL or office]) for this purpose.
> 1. May the records be used to compute and publish aggregate statistics in a commercial product? We would never
>    redistribute record-level rows, owner names or addresses. The product publishes no figure based on fewer than
>    [N] sales.
> 2. If so, are there attribution wording, refresh-frequency or rate limits we should follow? Is there a bulk
>    download or API you prefer we use?
> 3. [Specific question]
> 4. If a fee applies, please quote it. We will not buy anything without separate approval.
>
> We do not collect owner names, contact details or any personal information. A written reply (email is fine) is
> enough for our records.

## Requests

| # | Publisher | Dataset | Reach (counties, population) | Specific question | Unblocks |
|---|---|---|---|---|---|
| 1 | Indiana DLGF and Indiana Business Research Center | STATS Indiana sales disclosure files | 92 counties, 7.0 M | The files carry no licence. May disclosure-form records be used for statistics in a commercial product? | Indiana statewide (largest single gain) |
| 2 | New York ORPTS | RP-5217 bulk sales | 57 counties outside NYC, 11.4 M partial | A bulk statewide file, under which terms? | New York statewide |
| 3 | Fairfax County DTA | Sales layer | 1 county, 1.2 M | Licence of the open-data sales layer | Virginia's largest county |
| 4 | Douglas County CO and Denver Assessor | Sales datasets | 2 counties, 1.1 M | Licence (no licence is stated) | Colorado front range |
| 5 | Cuyahoga County Fiscal Officer | Property sales transfers | 1 county, 1.2 M | Licence (no licence is stated) | Ohio's largest county |
| 6 | Franklin County OH Auditor | ParcelSalePoints | 1 county, 1.4 M | Licence (no licence is stated) | Ohio |
| 7 | Buncombe County NC; York County SC | Parcel sales layers | 2 counties | Licence (no licence is stated) | Carolinas |
| 8 | Adams County CO Clerk and Recorder and Assessor (720.523.6038) | Deed-type codes | already integrated | The meaning of each deed-type code, and whether codes changed over time (docs/nationwide/adams-fee-audit.md) | Verifies Adams non-market typing |
| 9 | Wisconsin DOR | RETR data | 72 counties, 6.0 M | Is there an unauthenticated bulk or statistics-only route? The current access is a login. | Wisconsin statewide |
| 10 | Iowa DOR (data@iowa.gov) | Declaration of Value records | 99 counties, 3.2 M | Can a record-level extract without names be released? | Iowa statewide |
| 11 | Kentucky DOR Office of Property Valuation | PVA sales | 120 counties, 4.6 M | An Open Records request for a residential sales extract (no names) | Kentucky statewide |
| 12 | Arkansas Assessment Coordination Division | Screened ratio-study sales file | 75 counties, 3.1 M | A FOIA request for the screened sales file (no names) | Arkansas statewide |
| 13 | South Dakota DOR; West Virginia Property Tax Division | Sales-ratio databases | statewide | A statistics-only extract | South Dakota and West Virginia |
| 14 | Maine Revenue Services (rett.tax.mrs@maine.gov) | Transfer-tax declarations | statewide, 1.4 M | Is there a de-identified or aggregate export? | Maine |
| 15 | Clark County NV Assessor | AOSales | 1 county, 2.4 M | Fee and terms. Quote only; buying requires owner approval. | Nevada (73% of the state) |
| 16 | Maricopa County Assessor | ST42025 sales affidavits | 1 county, 4.7 M | Is statistics-only use allowed under the $400 licence? Is a no-fee route available? | Arizona |
| 17 | Pitt County NC | Parcel Sales History | 1 county | None. The licence is CC BY-SA: the owner must decide whether derived statistics can carry share-alike. | Pitt County |

Population figures:
- Taken from configs/jurisdiction_registry.yaml and the v13 coverage roadmap.
- County figures are PEP July 2025 values from snapshot snap-b7fce948a2a9c8ba, rounded.

Answers belong in each registry entry's `sources[].note`, with the date. Approval moves to configs/property_sources.yaml
(`terms_quote`, `approved: true`) only after the written reply is quoted.
