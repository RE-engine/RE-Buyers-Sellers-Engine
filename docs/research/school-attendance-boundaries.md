# School attendance boundaries, crosswalks and enrollment: what exists and what it could support (2026-12-06)

**Conclusion:** nothing is ingested. A public attendance-zone dataset exists, but it is a decade old and
experimental. The crosswalk and enrollment sources wait on owner decision 15 (D1), and outcome data stays out
(D3). This page records the options so the owner can decide. See also
[school-premium-evaluation.md](school-premium-evaluation.md).

## Attendance boundaries

| Source | Coverage | Status | Usable here? |
|---|---|---|---|
| NCES EDGE School Attendance Boundary Survey (SABS), [2015–16](https://catalog.data.gov/dataset/school-attendance-boundary-survey-2015-2016) | Boundaries for more than 70,000 schools in over 12,000 districts; polygons (shapefile, GeoJSON or ArcGIS service); documentation NCES 2018-099 | Experimental collection, 2013–14 and 2015–16 only; not continued | Only as a historical snapshot. Zones are redrawn often, so applying 2015–16 zones to later sales misassigns homes near the lines that matter |
| District-published zone maps | Varies by district; many publish address lookups only | No common format or terms; each would need its own terms check | Not at scale |
| Commercial boundary products | National, current | Paid licenses | Outside the $0 scope |

A district is not an attendance zone: one unified district can contain dozens of elementary zones. Every
school-level claim would need zones, not districts.

## Crosswalks (pending owner decision 15, D1)

- The Census school district relationship files and NCES CCD district identifiers would link districts to counties,
  tracts and blocks. With block-level population weights, district ACS profiles could be compared with metro and
  county ones.
- These are U.S. government files with no license barrier. They are not ingested only because D1 has not approved
  them. The parser work is small: a block-to-district table, then population-weighted shares.
- A zone-level crosswalk (block to SABS zone) is possible for 2015–16 only.

## Enrollment (pending D1)

- CCD district membership (enrollment counts by grade) is public and annual, published a year or more after the school year.
- Enrollment counts describe district size and its trend, not quality, so they are not outcome data under D3. They
  still wait on D1 because they come from the CCD.
- Enrollment change is a plausible descriptive migration signal for families with children. It would be labelled
  descriptive and validated like the indices before any predictive use.

## Separating district effects from neighborhood effects

- A boundary-discontinuity design compares homes on either side of a zone boundary with boundary fixed effects.
  It needs geocoded transaction prices with house characteristics, which the engine does not have and cannot get
  for free ([sources](market-data-sources.md)).
- Using aggregates instead (district median values) cannot separate the school from the housing stock, location or
  income, so no premium estimate is produced (decision 16).
- **Is the transaction data sufficient?** Not with what the engine has:

  | Data the engine holds | What it is | What the design needs |
  |---|---|---|
  | HMDA | Loan amounts, no sale price or house characteristics, located only to the tract | Sale prices with house characteristics |
  | FHFA | Indexes, not individual sales | Individual sales |
  | ACS | Area medians | Geocoded homes near a boundary |

## Owner questions

1. D1: approve the Census relationship files and the CCD (crosswalk and enrollment)?
2. Ingest SABS 2015–16 as a historical reference layer, clearly dated? Recommendation: no. Its age makes misuse
   likely, and the engine needs no zone-level claim while D3 and decision 16 stand.
