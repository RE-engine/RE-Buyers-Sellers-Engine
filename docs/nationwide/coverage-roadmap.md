# Transaction coverage and the roadmap for the remaining gaps (transform v14, 2026-12-07)

Measured in snapshot snap-588c3d291113130f (`GET /api/v1/coverage/transactions`, `/coverage/jurisdictions`).

## Where coverage stands

Denominators cover the 50 states and DC at current county-equivalents, with Connecticut as planning regions:

- population: Census PEP, July 2025;
- housing units: ACS 5-year 2020-2024;
- home-purchase loan originations: HMDA 2024. This is a proxy for transaction volume and leaves out cash sales.

Every covered county matched its denominators: none was unmatched.

| Evidence level | Counties | Population | Housing units | HMDA purchase loans |
|---|---|---|---|---|
| transaction_records (every recorded sale) | 187 | 15.6% | 16.1% | 15.1% |
| latest_sale_records (each parcel's latest sale only) | 67 | 7.7% | 7.5% | 7.0% |
| **All** | **254 of 3,144 (8.1%), 13 states** | **23.3%** | **23.6%** | **22.1%** |

Completeness check: in 2024, usable residential sales per HMDA purchase loan, by group (cash sales and non-mortgaged
buyers push the ratio above 1):

| Group | Ratio | Note |
|---|---|---|
| Illinois outside Cook | 1.49 | |
| Adams County, CO | 1.23 | v13 |
| New York City | 1.74 | |
| Cook | 1.34 | |
| Allegheny | 1.32 | |
| New Jersey | 1.23 | last sale only |
| Connecticut | 1.20 | |
| King | 1.02 | |
| Sarpy County, NE | 1.09 | v14; last sale only, a lower bound; the layer ends in October 2025, so 2024 is the latest year |
| Twin Cities | 0.80 | last sale only, keyword-typed homes |
| DC | 0.56 | the residential file has no condominiums |

No group falls so far below the others that it suggests missing records. DC's figure is a known gap in its typing,
not in its records.

## Remaining population, by registry status (configs/jurisdiction_registry.yaml, v14)

Every state now has a survey status (`not_surveyed` is empty). Candidate evaluation: docs/nationwide/candidate-evaluation.md.

| Status | Population not covered | Share of US | Largest | Path |
|---|---|---|---|---|
| candidate | 72.5 M | 21.2% | Ohio 11.9 M, North Carolina 11.2 M, Michigan 10.1 M, Virginia 8.9 M, Tennessee 7.3 M, Indiana 7.0 M, Missouri 6.3 M | Written terms from each publisher (Indiana's statewide disclosure files first: one request covers 92 counties). Pitt County NC needs an owner decision on CC BY-SA. Drafts: docs/nationwide/permission-requests.md. |
| blocked | 71.0 M | 20.8% | California 39.4 M, Georgia 11.3 M, Arizona 7.6 M, Wisconsin 6.0 M, Nevada 3.3 M, New Hampshire 1.4 M, Maine 1.4 M | Paid (California county data sales, Georgia GSCCCA subscription, Maricopa $400 licence) or login-walled (Wisconsin RETR). Ask for no-fee statistics-only terms; purchases need owner approval (docs/nationwide/commercial-cost-benefit.md). |
| nondisclosure | 53.2 M | 15.6% | Texas 31.7 M, Louisiana 4.6 M, Utah 3.5 M, Kansas 3.0 M, Mississippi 3.0 M | `nondisclosure_alternatives` in the registry: FHFA indexes, UAD appraisals, ACS values, HMDA loans. Each is labelled with what it is not; none is a sale price. |
| integrated_partial | 38.8 M | 11.3% | Pennsylvania 11.8 M, New York 11.4 M, Washington 5.7 M, Colorado 5.5 M, Minnesota 2.6 M, Nebraska 1.8 M | New York: bulk RP-5217 request to ORPTS. Colorado: Douglas and Denver terms. Washington: Kitsap and Spokane are non-commercial only. |
| no_source_found | 26.6 M | 7.8% | Alabama 5.2 M, Kentucky 4.6 M, Oklahoma 4.1 M, Iowa 3.2 M, Arkansas 3.1 M, West Virginia 1.8 M | Agency checks (v14) found that the state agencies hold the sales (Iowa DOV, Kentucky PVA, the Arkansas, South Dakota and West Virginia ratio studies) but publish only aggregates. Each registry `survey.result` names the request to make. |

## Ordering principle

Statewide publications first, ranked by uncovered population:
- They reach every county with one terms review and one adapter.
- Illinois added 101 counties and 7.5 M people through a single configuration entry.

Then the largest counties of states with none, again by population.

Gates for every source:
- Terms are read and quoted before integration.
- `approved: true` is set in configs/property_sources.yaml.
- No purchase, login, scraping or access-control workaround.
- Estimated or assessed values never stand in for sale prices.

## Discovery pass (2026-12-07)

`python scripts/discover_property_sources.py` searched both catalogs for six sale-related terms and kept datasets with a
price column or a sale-like title: 141 candidates. The high-population ones are now in the registry. Spokane County
(CC BY-NC-SA) is recorded as prohibited for commercial use. The script lists catalog licence statements only; terms are
still read before any source is approved.
