# Geography expansion: options and rules (2026-12-06, third pass)

**Today the engine serves:** nation, state, county (Census vintage), metro (OMB 2023, with 2020-vintage segments
kept apart) and the three school district types. `pipelines/geography/keys.py` already knows the key widths for
tract, place, ZCTA and block group, and the API refuses them (`v1._parse_geo_list`). This page says what adding each
would take and which aggregations stay invalid. Nothing here was added in this pass.

## ZIP codes are not ZCTAs

- **ZIP codes are USPS delivery routes,** not areas. They change without notice, can be a single building or a PO
  box, and have no official boundary or population.
- **ZCTAs** (ZIP Code Tabulation Areas) are Census areas built from blocks, approximating the dominant ZIP of each
  block. They are redrawn once a decade (2010, 2020). Not every ZIP has a ZCTA (PO-box and single-building ZIPs
  have none), and a ZCTA can cover parts of several ZIPs.
- **Consequence:** the engine would publish ZCTA values labelled "ZCTA", never "ZIP". An address's ZIP lookup in the
  UI would have to say that the ZCTA is an approximation. ACS publishes ZCTAs in 5-year tables only.
- **A ZIP-to-county or ZIP-to-tract crosswalk** (HUD-USPS) needs a HUD token (see the source assessment) and is
  quarterly and address-weighted. It does not turn ZIP data into area data.

## Candidates

| Geography | Source data available | Main caveat | Effort | Recommendation |
|---|---|---|---|---|
| Tract | ACS 5-year (same summary files), HMDA (tract-level) | CVs are often over 30%; the 2020 tract redraw breaks series | Medium: about 85,000 geographies, several times the current rows (not measured) | First choice if the owner wants sub-county views; ACS 5-year only; reliability grade shown always |
| Block group | ACS 5-year, a subset of tables | Higher CVs still; many tables not published at this level | Medium | Not before tracts |
| ZCTA | ACS 5-year | See above; 2020 redraw | Medium | Only with the ZIP disclaimer above |
| County subdivision (towns in New England, townships) | ACS, PEP | Meaningful in 12 states only | Low to medium | Useful for New England; Connecticut's 2022 county change already needs planning regions |
| Micropolitan area | ACS 1-year (where over 65,000), ACS 5-year, PEP, BPS sums | Many are below the 1-year threshold | Low: the delineation file is held | Cheap next step: same rules as metros |
| School district | Already served (residents' ACS) | Crosswalks and enrollment wait on owner decision D1 | — | Keep the gates |

## Aggregation rules (unchanged, and binding on any new level)

- **Counts** sum from complete member sets only (`incomplete_members` otherwise). MOEs combine by the root of the sum
  of squares, flagged `moe_approximate`.
- **Rates** are recomputed as a ratio of summed numerators and denominators, never as an average of rates.
- **Medians and other quantiles never aggregate** (`unaggregatable`): a metro median is the published one or nothing.
- **Index values** (FHFA) never sum; the metro-division derivation is the documented exception.
- **No cross-vintage aggregation.** A 2010-based tract is not a 2020-based tract; a crosswalk (Census relationship
  files, weighted by housing units or population) would be a labelled, derived series, never spliced to the original.
- **Flows** (IRS gross migration) do not sum to areas that contain both ends of a move.

## Decision needed

Which level first. The recommendation is micropolitan areas (cheap, same rules), then tracts (ACS 5-year only).
ZCTAs only with the ZIP disclaimer.
