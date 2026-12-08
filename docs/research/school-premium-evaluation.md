# School-related housing premiums: can the engine justify an estimate? (2026-12-06)

**Conclusion: not with the data and approvals the project has.** The disabled premium study stays disabled (owner
items 15–16, spec D3). This page records why, and what a defensible study would need, so the owner can decide.
Nothing here adds outcome data or rates schools.

## What a credible estimate requires

A school premium is the part of a home's price explained by its school assignment, holding the house and the
neighborhood fixed. The literature gets near that only with fine-grained designs:

- **Attendance-zone boundary comparisons.** Black (1999, *Quarterly Journal of Economics*) compared sales on
  either side of elementary attendance-zone boundaries in Massachusetts.
- **Boundary fixed effects with sorting.** Bayer, Ferreira and McMillan (2007, *Journal of Political Economy*)
  showed that households sort on both sides of a boundary by income and race. Neighborhood composition therefore
  absorbs part of any raw "school" premium.

Both designs need **transaction-level sale prices with house characteristics, geocoded to attendance zones**, and a
school measure. The engine has none of these:

| Requirement | In the engine? | Note |
|---|---|---|
| Sale prices of individual homes | No | Out of scope (aggregate data only); no free licensed source was found ([sources](market-data-sources.md)) |
| Attendance-zone boundaries | No | The federal School Attendance Boundary Survey was last collected for 2015–16. Districts are not attendance zones: one district contains many zones |
| School measure | No, by decision | Outcome data is out of scope (D3) because of steering risk |
| District aggregates (ACS median value, income, mobility) | Yes | Describes district residents, not schools. District differences in home value mix school, housing stock, location, amenities and income |

## Why a district-level "premium" would mislead

- **Confounding.** Comparing ACS median home values across districts measures differences in housing stock, land,
  commuting access and household income at least as much as schools. No adjustment available at district
  aggregation separates them. Controlling for income, which the composition of residents largely produces, would
  still leave sorting bias of the kind Bayer et al. document.
- **Reverse causation.** Higher-value districts fund schools through property taxes, and wealthier residents
  affect measured outcomes. A cross-district correlation cannot show which way the effect runs.
- **Steering.** Publishing district "premiums" beside resident demographics invites use that the Fair Housing Act
  prohibits. That is the reason for the owner and legal gate (item 16).

## What the engine can support without new approvals

- District profiles of residents from ACS: mobility, tenure, income, home values. These are already built, with
  as-of rules and reliability grades, and describe residents only.
- Migration patterns into districts with ACS movers (`acs_moved_past_year_rate` and the state and abroad rates).
  These are descriptive and carry no school claim.
- Never: admission probabilities, school ratings or a premium estimate.

## If the owner wants a defensible study later

1. A legal review of steering risk, and approval of decision D3.
2. A licensed source of geocoded sales with house characteristics. That would be a paid dataset, outside the $0
   scope.
3. Current attendance-zone boundaries from each district, which are not public in one place.
4. A boundary-discontinuity design with boundary fixed effects:
   - report the estimate with clustered confidence intervals and the share explained by neighborhood composition;
   - describe it as an association, with the design's assumptions stated.
