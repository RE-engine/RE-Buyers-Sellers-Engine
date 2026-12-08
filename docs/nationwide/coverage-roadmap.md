# Transaction coverage and the roadmap for the remaining gaps (transform v13, 2026-12-07)

Measured in snapshot snap-b7fce948a2a9c8ba (`GET /api/v1/coverage/transactions`, `/coverage/jurisdictions`).

## Where coverage stands

Denominators cover the 50 states and DC at current county-equivalents, with Connecticut as planning regions:

- population: Census PEP, July 2025;
- housing units: ACS 5-year 2020-2024;
- home-purchase loan originations: HMDA 2024. This is a proxy for transaction volume and leaves out cash sales.

Every covered county matched its denominators: none was unmatched.

| Evidence level | Counties | Population | Housing units | HMDA purchase loans |
|---|---|---|---|---|
| transaction_records (every recorded sale) | 187 | 15.6% | 16.1% | 15.1% |
| latest_sale_records (each parcel's latest sale only) | 66 | 7.7% | 7.5% | 6.9% |
| **All** | **253 of 3,144 (8.0%), 12 states** | **23.3%** | **23.5%** | **22.0%** |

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
| Twin Cities | 0.80 | last sale only, keyword-typed homes |
| DC | 0.56 | the residential file has no condominiums |

No group falls so far below the others that it suggests missing records. DC's figure is a known gap in its typing,
not in its records.

## Remaining population, by registry status (configs/jurisdiction_registry.yaml, v13)

Every state now has a survey status (`not_surveyed` is empty). Candidate evaluation: docs/nationwide/candidate-evaluation.md.

| Status | Population not covered | Share of US | Largest | Path |
|---|---|---|---|---|
| candidate | 74.5 M | 21.8% | Ohio 11.9 M, North Carolina 11.2 M, Michigan 10.1 M, Virginia 8.9 M, Tennessee 7.3 M, Indiana 7.0 M, Missouri 6.3 M | Written terms from each publisher (Indiana's statewide disclosure files first: one request covers 92 counties). Pitt County NC needs an owner decision on CC BY-SA. Sarpy NE (public domain) once its layer is current. |
| blocked | 64.9 M | 19.0% | California 39.4 M, Georgia 11.3 M, Arizona 7.6 M, Wisconsin 6.0 M, Vermont 0.6 M | Paid (California county data sales, Georgia GSCCCA subscription, Maricopa $400 licence) or login-walled (Wisconsin RETR). Ask for no-fee statistics-only terms; purchases need owner approval. |
| nondisclosure | 53.2 M | 15.6% | Texas 31.7 M, Louisiana 4.6 M, Utah 3.5 M, Kansas 3.0 M, Mississippi 3.0 M | `nondisclosure_alternatives` in the registry: FHFA indexes, UAD appraisals, ACS values, HMDA loans. Each is labelled with what it is not; none is a sale price. |
| integrated_partial | 37.0 M | 10.8% | Pennsylvania 11.8 M, New York 11.4 M, Washington 5.7 M, Colorado 5.5 M, Minnesota 2.6 M | New York: bulk RP-5217 request to ORPTS. Colorado: Douglas and Denver terms. Washington: Kitsap and Spokane are non-commercial only. |
| no_source_found | 32.7 M | 9.6% | Alabama 5.2 M, Kentucky 4.6 M, Oklahoma 4.1 M, Nevada 3.3 M, Iowa 3.2 M, Arkansas 3.1 M | The catalog search found nothing. Next: agency checks (Iowa and Kentucky revenue departments, Clark County NV assessor). |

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
