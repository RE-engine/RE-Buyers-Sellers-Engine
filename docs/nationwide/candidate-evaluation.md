# Evaluation of discovered property-sale candidates (2026-12-07)

`python scripts/discover_property_sources.py --evaluate` searched the Socrata Discovery API and ArcGIS Online for six
sale terms. It found 141 datasets with a price column or a sale-like title; 8 were already registered. For each of the
other 133 the script read the item's full licence text, its publishing organization, its fields and its row count.
The licence class is a triage aid: nothing is approved from it, and terms are read before any integration.

| Licence class | Datasets | Meaning |
|---|---|---|
| no_license | 92 | Nothing stated. Public access is not permission: written terms are needed. |
| terms_or_disclaimer | 22 | Disclaimers or use constraints, not a licence (Fairfax, Douglas CO, Virginia Beach, Denver, Cuyahoga). |
| prohibited | 12 | Non-commercial or internal use only (Kitsap, Weld, Spokane). |
| open_attribution / share_alike | 4 | CC BY 4.0 (Charlottesville, Waupaca), CC BY-SA (Pitt County NC), Hamilton (Ontario, out of scope). |
| open_public_domain | 3 | Sarpy County NE (CC0-style dedication), Hartford (CT, already covered statewide), Norfolk FY23. |

Populations: Census PEP vintage 2025, July 1, 2025.

## Ranked by additional population, history, reliability and permitted use

| Candidate | Rows | Licence | Decision |
|---|---|---|---|
| Adams County, CO (555 k people) | 771,850 | CC BY 4.0 | **Integrated (v13).** Class join and fee check verified. |
| Fairfax County, VA (1.17 M) | 1,448,991 | disclaimer link | Written terms needed (largest single gain). |
| Douglas County, CO (0.40 M) | 687,842 | "for information purposes" | Written terms needed. |
| Virginia Beach, VA (0.45 M) | 598,776 | access-constraints text | Written terms needed. |
| Kitsap County, WA | 539,011 | non-commercial | Not usable. |
| Buncombe County, NC (0.28 M) | 393,839 | none | Written terms needed. |
| Denver, CO (0.74 M) | 316,314 | use constraints | Written terms needed. |
| Pitt County, NC (0.18 M) | 286,540 | CC BY-SA | Owner decision: share-alike may attach to published statistics. |
| Weld County, CO | 244,294 | internal use only | Not usable. |
| Cuyahoga County, OH (1.23 M) | 138,445 (2021 on) | disclaimer link | Written terms needed. |
| York County, SC (0.31 M) | 134,542 | none | Written terms needed. |
| Sarpy County, NE (0.21 M) | 76,863 | public domain | Not integrated: latest sale per parcel, and no sale after early November 2025, so the only year a latest-sale source publishes would be incomplete. Integrate when current. |
| Charlottesville, VA (44 k) | 66,383 | CC BY 4.0 | Possible: needs a join to Parcel Area Details for property class. Small. |
| Waupaca County, WI (51 k) | 24,953 | CC BY 4.0 | Possible: consideration and transfer fee (fee check), no class. Small. |

The others are small counties, single towns, demo or training layers (LocalGov templates, university and private
accounts), commercial publishers (Lennar), out-of-scope topics (BLM leases, waste transfer stations) or Canada.

## Statewide sources found in the state survey (configs/jurisdiction_registry.yaml)

| State | Source | Status |
|---|---|---|
| Indiana (7.0 M) | STATS Indiana sales disclosure files, statewide from July 2008 | candidate: offered "for research", no licence; files carry buyer and seller names |
| Georgia (11.3 M) | GSCCCA PT-61 statewide transfer-tax index | blocked: premium subscription |
| Arizona (7.6 M) | Maricopa Assessor sales affidavits ($400, licensed); no ADOR bulk file | blocked: paid |
| California (39.4 M) | County assessor data sales (Fresno $15,425.25 per quarterly file) | blocked: paid |
| Tennessee (7.3 M) | Comptroller assessment data (interactive); THDA county aggregates | candidate: ask for a sales extract |

Thirteen smaller states (AL, AR, DE, HI, IA, KY, ME, NV, NH, OK, RI, SD, WV) returned no transaction dataset in the
catalog search and are marked `no_source_found`, which is not proof that none exists.
