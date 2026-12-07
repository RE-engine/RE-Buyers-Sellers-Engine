# Nationwide geography: types, nesting, vintages (2026-12-07)

Supersedes the options in [geography-expansion.md](../research/geography-expansion.md) for what is now built. The
aggregation rules there still bind every level: counts sum only from complete member sets, rates are recomputed from
summed parts, medians never aggregate, no cross-vintage aggregation, flows never sum to areas containing both ends.

## What is served

Core types (unchanged routes): nation, region (4 Census regions), census_division (9 Census divisions, 1 New England
to 9 Pacific, transform version 10; FHFA HPI and NMDB publish them), state, county, metro (OMB 2023), metro_division
(OMB 2023 metropolitan divisions, transform version 10), school districts. A metropolitan division is a county group
inside one of the 13 divided metros (37 divisions in the 2023 delineation; NMDB covers 33 of them). Its counties and parent metro are in `metro_members.division`. FHFA publishes
its HPI and NMDB mortgage performance for the divisions of the largest divided metros, and they are served as
published; FHFA HPI parent metros are still derived from them as before. Small-area types
(`/api/v1/small-areas`): micro, county_subdivision, place, zcta, zip, zip3, tract, block_group, permit_office.

| Type | Identifier | Parent by GEOID | Vintages held | Areas in the 2020-2024 ACS lists (50 states, DC, PR) |
|---|---|---|---|---|
| micro | CBSA code (5) | none; member counties from the OMB 2023 delineation | `cbsa2023`, older per 1-year release | 542 micropolitan areas |
| county_subdivision | state+county+cousub (10) | county | `acs2019`, `acs2024` | 36,421 |
| place | state+place (7) | state only (places cross counties) | `acs<year>` | 32,330 |
| zcta | ZCTA5 (5) | none | `census2010` (2015-2019 release), `census2020` (2020-2024) | 33,772 (2020), 33,120 (2010) |
| zip / zip3 | USPS code (5 / 3) | none | `usps_zip`, `usps_zip3` | 19,024 ZIPs and 882 ZIP3s with FHFA indexes |
| tract | state+county+tract (11) | county | `census2010`, `census2020` | 85,382 (2020), 74,001 (2010) |
| block_group | tract+BG (12) | tract | `census2010`, `census2020` | 242,297 (2020), 220,333 (2010) |
| permit_office | state+BPS 6-digit ID (8) | state; county from the file | `bps` | about 20,000 permit-issuing jurisdictions |

Identifiers are strings everywhere; widths are checked at the API (`422 invalid_geography`), so a dropped leading
zero (Alabama 01, ZCTA 00601) is refused, never padded silently from a number.

## Vintage rules

- **Tracts, block groups, ZCTAs** follow the decennial census: the 2015-2019 5-year release uses 2010 areas, the
  2020-2024 release 2020 areas (`acs.DECENNIAL_GEOGRAPHY`). An end year not in that table is refused until someone
  verifies its geography; 2010 and 2020 tracts are never joined, and no growth is computed across them.
- **FHFA tract index** IDs match 2020 tracts (63,917 of 63,930 found in the ACS 2020 list on 2026-12-07; 12 only in the
  2010 list). **UAD tract** IDs are also mostly 2020 tracts (about 21,000 per year only in the 2020 list, about 750
  only in the 2010 list, about 100 in neither); both are keyed `census2020` and the residue is counted, not dropped.
- **Places and county subdivisions** are redrawn every year (annexations); each ACS release keeps its own vintage
  (`acs2024`), so a series across releases is never spliced silently.
- **Micropolitan areas** carry the release's OMB delineation (`cbsa2023` for 2023+ releases).

## ZIP codes and ZCTAs

USPS ZIP codes are delivery routes; ZCTAs are Census areas built from blocks to approximate them. The engine keeps
them as two types: ACS values are `zcta`, FHFA values are `zip`. They are never joined on the shared digits, and the
UI label is "ZCTA (approximates ZIP code)". A ZCTA can cross county and state lines: the 2020 ZCTA-county
relationship file (46,960 links) is served as overlaps with land-area shares, and a county filter on ZCTAs returns
every ZCTA that overlaps the county, with a note. Shares are land area, not population, and never move values.

## Non-nesting and overlaps documented

| Relationship | Source | Rows | Use |
|---|---|---|---|
| ZCTA (2020) -> county | Census 2020 relationship file | 46,960 | overlaps, county filter |
| tract 2020 -> tract 2010 | Census 2020 relationship file | 126,450 | redraw documentation; no crosswalked values |
| micro -> county | OMB 2023 delineation | 663 counties | membership |
| permit office -> place, county subdivision, county | BPS file codes | per office | links, never identities |

## Unusual areas

- **Alaska**: boroughs and census areas are county equivalents; the 2019 split of Valdez-Cordova (02261) into
  Chugach (02063) and Copper River (02066) is a code change, already detected as a series break.
- **Connecticut**: 2022+ files use nine planning regions (09110-09190) instead of eight counties. ACS 2020-2024 tracts
  carry planning-region county codes; the 2020 relationship files and some FHFA/UAD tract IDs use the old codes. Of
  the 880 2020-tract IDs that only FHFA or UAD files use (no ACS name), 866 are Connecticut and 14 New York.
- **Virginia** independent cities are county equivalents; **Hawaii**'s Kalawao County (15005) is tiny and often
  suppressed; **Puerto Rico** (72) is published by ACS and kept, but reported separately from the 50 states and DC
  in the coverage registry.

## Measured coverage

`GET /api/v1/coverage/registry` reports, per source, metric, type and vintage: areas with a value, the universe from
the geography lists, the coverage share, states (of 50 + DC) with any value and the missing ones, and how many latest
values are unreliable (CV over 30%). Nothing is called complete unless every area in the universe has a value. The
universe is every area of that type and vintage the snapshot knows, so 2020 tracts count 86,262 (85,382 in the ACS
list plus the 880 source-only IDs above). Each product is its own row: ACS 1-year covers only areas of 65,000+.
