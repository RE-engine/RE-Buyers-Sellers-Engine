# Transaction coverage and the roadmap for the remaining gaps (transform v12, 2026-12-07)

Measured in snapshot snap-8b62cf97eecf1956 (`GET /api/v1/coverage/transactions`, `/coverage/jurisdictions`).

## Where coverage stands

Denominators cover the 50 states and DC at current county-equivalents, with Connecticut as planning regions:

- population: Census PEP, July 2025;
- housing units: ACS 5-year 2020-2024;
- home-purchase loan originations: HMDA 2024. This is a proxy for transaction volume and leaves out cash sales.

Every covered county matched its denominators: none was unmatched.

| Evidence level | Counties | Population | Housing units | HMDA purchase loans |
|---|---|---|---|---|
| transaction_records (every recorded sale) | 186 | 15.4% | 15.9% | 14.9% |
| latest_sale_records (each parcel's latest sale only) | 66 | 7.7% | 7.5% | 6.9% |
| **All** | **252 of 3,144 (8.0%)** | **23.1%** | **23.4%** | **21.8%** |

Completeness check: in 2024, usable residential sales per HMDA purchase loan, by group (cash sales and non-mortgaged
buyers push the ratio above 1):

| Group | Ratio | Note |
|---|---|---|
| Illinois outside Cook | 1.49 | |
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

## Remaining population, by registry status (configs/jurisdiction_registry.yaml)

| Status | Population not covered | Share of US | Largest | Path |
|---|---|---|---|---|
| not_surveyed | 128.3 M | 37.5% | California 39.4 M, Georgia 11.3 M, North Carolina 11.2 M, Arizona 7.6 M, Tennessee 7.3 M, Indiana 7.0 M | Survey statewide sources first (Indiana sales disclosure, North Carolina counties, Arizona and Nevada assessors), then the largest counties. `scripts/discover_property_sources.py` lists candidates from the Socrata Discovery and ArcGIS search APIs; the declarative adapter integrates approved ones. |
| nondisclosure | 53.2 M | 15.6% | Texas 31.7 M, Louisiana 4.6 M, Utah 3.5 M, Kansas 3.0 M, Mississippi 3.0 M | No public price records. Only MLS or commercial deed data (paid, decision N2) would give prices. Until then use aggregates (FHFA HPI, HMDA, ACS, Census, NMDB, CFPB), labeled as such. |
| integrated_partial | 31.5 M | 9.2% | Pennsylvania 11.8 M, New York 11.4 M, Washington 5.7 M, Minnesota 2.6 M | New York: ask ORPTS for a bulk RP-5217 extract (SalesWeb is interactive only). Pennsylvania: Philadelphia needs written permission; county-by-county otherwise. Washington and Minnesota: check state excise-tax and eCRV data. |
| candidate | 43.2 M | 12.6% | Ohio 11.9 M (Franklin), Michigan 10.1 M (Detroit), Virginia 8.9 M (Arlington, Norfolk, Fairfax), Missouri 6.3 M (St. Louis), Colorado 6.0 M (Adams, Denver) | Written license terms from each city or county: their catalog records state none or only a disclaimer, and public access is not permission. Adams County (CC BY 4.0, 771,850 sales) is the exception: it needs a custom adapter joining sales to parcel class. |
| blocked | 6.6 M | 1.9% | Wisconsin 6.0 M (RETR now behind My Tax Account), Vermont 0.6 M (HTTP 403) | Ask the departments of revenue and taxes for bulk access. Login walls and 403s are not worked around. |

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
