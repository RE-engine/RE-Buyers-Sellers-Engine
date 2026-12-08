# Connecticut multi-parcel rule: audit of possible undercounting (2026-12-07)

**Rule (pipelines/property/build.py).** OPM's file has no parcel id or deed number. One price on one date in one town
appears on several rows either because one deed conveyed several properties (multi-parcel: the price covers all of
them) or because separate sales happened to share a price. The build cannot tell these apart. It excludes every row of
such a group as `excluded_multi_parcel`, together with non-use code 17 (one sale across two towns).

**Local counts.** These are residential rows, calendar 2007-2024, from snapshot snap-11fc12020241027a.

| Status | Rows |
|---|---|
| usable | 562,713 |
| excluded_non_market | 164,314 |
| excluded_multi_parcel, same town, date and price | 10,607 |
| excluded_multi_parcel, code 17 | 981 |

**Address check.** Server-side aggregates on data.ct.gov (SoQL `count(DISTINCT address)`): addresses were counted
by the server, never downloaded or stored. The scope is residential rows with a blank non-use code, a price of $2,000
or more, and 2007-2024: 528,385 rows in all. These groups share town, date and price:

| Group | Groups | Rows | Reading |
|---|---|---|---|
| same address, pair | 44 | 88 | one sale reported twice: 44 real sales lost |
| different addresses: single family | 1,494 | 3,045 | mostly portfolio or one-deed transfers; some coincidences |
| different addresses: mixed types (e.g. single family and condo) | 1,127 | 2,310 | almost surely one deed covering several properties |
| different addresses: condo | 495 | 1,119 | developer sales at a list price: plausibly separate sales |
| different addresses: two-, three-, four-family | 189 | 409 | mostly one-deed transfers |

The other 3,636 local exclusions come from groups that include a record with an assessment-only non-use code or a
non-residential record at the same price. Those groups are excluded the same way.

**Bounds on undercounting legitimate sales (2007-2024, residential, blank-coded).**
- Lower bound: 44 sales (0.008%), the same-address duplicates.
- Plausible: about 1,160 sales (0.2%), the duplicates plus every condo row.
- Upper bound: 6,971 rows (1.3%), every row of every group treated as a separate sale.
- By year the rule removes 1.3-2.5% of otherwise usable residential sales: from 248 in 2011 to 1,267 in 2021.
  Counts in `property_recorded_sales` are therefore low by at most about 2.5%.
- Effect on the statewide median, if every excluded row were counted as a sale: 2007 $285,000 (no change), 2014
  $257,500 instead of $258,000, 2021 $310,000 (no change), 2024 $386,000 instead of $390,000 (-1.0%). The excluded rows
  are cheaper: their median was $328,000 in 2024. Including them would pull medians down by at most about 1%.

**Decision.** Keep the rule. Counting a multi-parcel price as several sales would overstate both counts and prices,
which is worse than a small undercount. Splitting the condo groups would need the unit address, which the adapter
deliberately does not request. The bounds are recorded here and in `configs/property_sources.yaml` (open_issue),
and the flag stays `excluded_multi_parcel`.
