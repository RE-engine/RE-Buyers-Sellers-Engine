# School district migration intelligence: specification

Status, 2026-12-05: **partially implemented, descriptive only; owner decisions open.**

## Purpose

Describe how many households and residents move into and out of school districts, and their aggregate housing and household characteristics, using official survey geography.

The module does **not** rate schools, rank school quality, estimate school "premiums" on home prices, or make any claim about college admission. No such data is ingested, and none of these claims may be inferred from these outputs.

## What exists now (real data)

**Coverage.** ACS 2020–2024 5-year estimates are ingested for about 10,900 unified, 1,980 elementary and 500 secondary districts. ACS 1-year estimates cover about 940 unified districts with 65,000+ residents.

**Metrics (20).** Tenure, households with children, mobility, income distribution, home value, cost burden and owner age. The mobility metrics are:
- moved in the past year
- moved from a different state
- moved from abroad

**Routes.**
- `/geographies/school_district_unified/{GEOID}/profile`: latest value per metric, with MOE, flags and provenance.
- `/rankings?geo_type=school_district_unified&state=48&metric=acs_moved_from_different_state_rate&product=acs5`: a single-release, single-period ranking within a state. Estimates with CV above 30% are excluded and counted; tested.
- `/compare`: up to five districts, with 90% significance tests on one common release.
- `/geographies/school_district_unified/{GEOID}/signals`: change signals, which currently return no district changes (see B1).

**Real example.** In Texas, 2020–2024 ACS 5-year, the districts with the highest share of residents who moved from another state are military-base districts: Lackland ISD (58.7%, CV 4%) and Fort Sam Houston ISD (40.2%). Mobility rankings therefore reflect institutional populations, not only housing demand.

## Blockers

- **B1. Change over time.** Census re-vintages school-district boundaries every year (`sd2019` … `sd2025`).
  - Under decision 0002, change is computed only within one geography vintage, so district change signals and growth stay unavailable.
  - Unblocking needs the Census boundary-change records or relationship files for school districts. With those, unchanged districts can be marked comparable across vintages.
- **B2. Enrollment.** NCES Common Core of Data publishes annual district membership. It is a free, candidate source, not yet probed.
  - Enrollment change is the most direct "families moving in" indicator, but it also moves with charter, private and home-schooling shifts.
  - Adding it needs source approval (D1).
- **B3. Attendance zones.** No current national public source exists. School-level assignment and house-to-school mapping are therefore **blocked**.
- **B4. District-to-county or metro rollups.** These need the Census school district relationship files to list the districts inside a market. Without them, the state filter is the only market scoping.
- **B5. Outcomes and quality.** Test scores, ratings, graduation rates and college outcomes are out of scope. Using them to market housing raises fair-housing steering risk, so any addition is an explicit owner and legal decision (D3). **No admission probabilities will be produced.**

## Interfaces (proposed, for when the blockers clear)

- `district_change(geoid, metric, from_vintage, to_vintage) -> Change | Unavailable(reason)`: only for districts certified unchanged between the vintages.
- `districts_in_market(geo_type, geo_id, vintage) -> list[DistrictShare]`: with population-weighted overlap from the relationship files.
- `/school-districts/{geoid}/enrollment`: NCES membership by year, with suppression flags, if D1 approves it.

## Owner decisions (open)

- **D1.** Approve NCES CCD membership and the Census school district relationship files as new free sources.
- **D2.** Display policy for districts dominated by group quarters or military populations. Options are a flag or exclusion from rankings.
- **D3.** Confirm that school performance or outcome data stays out of scope, given the steering risk.

## Compliance

- Aggregates for official geographies only.
- No individual, household-level or protected-class targeting.
- Rankings describe residents' measured mobility, not school or neighborhood quality.
