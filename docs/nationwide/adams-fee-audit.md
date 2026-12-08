# Adams County, Colorado: documentary-fee rule audit (2026-12-07)

**Rule.** A sale of $500 or more whose Colorado documentary fee ($0.01 per $100 of consideration, C.R.S. 39-13-102)
differs from price / 10,000 by more than $1 has unverified consideration and is typed non-market. Deed codes QC, PTD,
SHD, TTD, DTH, AFF, MRG and ORD are also non-market. Residential = the account's current type (flag
`classified_by_current_use`).

**The 12,061 records.** Residential accounts, price $500 or more, a deed code not in the non-market list, all years,
failing the fee rule (raw files, before deduplication):

| Reason | Records | Note |
|---|---|---|
| fee zero or missing | 10,930 | almost all before 2000: legacy rows carry no fee. 2000-2025: 428 |
| fee present, does not match | 1,131 | 2000-2025: 1,138 with a $500 floor; 744 within 5% of the price, 231 imply a higher price (median +13%), 135 a lower one (median -18%), 28 are off by a factor of 10 |

Published statistics start in 2000 (`FIRST_YEAR`), so the pre-2000 legacy rows do not affect them.

**Sensitivity, residential sales 2015-2025 (raw, before multi-parcel and duplicate exclusion).**

| Rule | Records 2015-2025 | 2024 records | 2024 median | 2019 median |
|---|---|---|---|---|
| A: current ($1 tolerance) | 152,420 | 13,599 | $605,000 | $383,000 |
| B: $1 or within 5% | 152,945 (+0.3%) | 13,602 | $605,000 | $383,000 |
| C: zero fee treated as unknown | 152,763 (+0.2%) | 13,607 | $605,000 | $382,900 |
| D: no fee check | 153,474 (+0.7%) | 13,614 | $605,000 | $382,700 |

(These raw figures include multi-account receipts, which the build excludes as multi-parcel. The published 2024
figures are 8,727 sales and a $510,000 median.)

**Decision.** Keep rule A. The defensible alternatives change counts by under 1% and medians by at most $300.
Rule B would be the next choice if the county confirms that recorded consideration and fee basis can differ (personal
property); it is not adopted without that confirmation.

**Deed codes.** No legend is published: the Assessor Data Descriptions PDF lists the field only, and Colorado's
annual sales-study files give qualification reasons, not deed types. The non-market code list is an interpretation of
common Colorado abbreviations (quitclaim, public trustee, sheriff, treasurer, death certificate, affidavit, merger,
court order). It stays recorded as unverified, and the fee check is the primary validator. Open item: ask the Adams
County Clerk and Recorder or Assessor (720.523.6038) for the document-type list.

**Account matches.** All 771,850 sales match an account in Property Values. The 190,891 accounts repeat about five
times each with identical content. Only 2 accounts have rows that disagree on type: they get no type, so their sales
are not residential. Nothing further can be resolved without the county's account history.
