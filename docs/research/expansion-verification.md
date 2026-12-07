# Corporate expansion register: source corroboration and county outcomes (2026-12-06)

Two read-only checks of the 87-event register (`configs/intelligence/corporate_expansion_events.json`, unchanged).
Neither replaces the analyst verification that owner decision 14 (P1 D5) requires.

## 1. Do the cited pages say what the register says?

`uv run python scripts/verify_expansion_sources.py --out docs/research/expansion-verification.json` fetched each of
the 153 cited pages once, on 2026-12-07 UTC (second run, after the corrections below). A page *corroborates* an
event when it names the organization and either states the announced job count (current, or at announcement for
revised events) or names the place.

| Fetch outcome | Pages |
|---|---|
| Read | 136 |
| Blocked automated access (401/403/429/503) | 12 |
| Not HTML (PDF and similar; not read) | 3 |
| Network error | 2 |

| Classification | Events | Rule |
|---|---|---|
| Confirmed announcement | 82 | A company, government or regulatory page corroborates it |
| Reported only | 5 | Only news pages corroborate it (Kore Power, Hapag-Lloyd, Meyer Burger, Airbus Mobile, ABB Auburn Hills), or the register status is `reported` (Airbus) |
| Unverified in this run | 0 | No cited page corroborated it (4 in the first run) |

**Corrections made in the second audit (2026-12-06), each against a page fetched and read:**

| Event | Was | Now | Source |
|---|---|---|---|
| `kubota-na-hq-grapevine-2015` | 340 jobs, $50M, 2015-05 (PDF only) | 344 jobs, $51M, 2015-05-14 | Texas governor's release |
| `tokyo-electron-austin-rd-2025` | cited a news index page that does not name the company; 2025-05 | 2025-05-22, no job figure (none announced) | Texas governor's TSIF grant release |
| `hyundai-metaplant-bryan-ga-2022` | 8,500 jobs | 8,100 jobs (the announcement figure) | Georgia governor's release, 2022-05-20. Georgia's later figure of 8,500 is on a page that blocks automated checks and carries no date, so it is noted, not recorded as a revision |
| `astrazeneca-albemarle-va-2025` | announced 2025-07-21 | 2025-10-09 | VEDP and AstraZeneca releases. The July plan named Virginia but no county or job figure; a point-in-time view must not place the Albemarle jobs in July |
| `intel-new-albany-oh-2022` | revised in 2025 with no initial job figure (as-of views before 2025 showed none) | initial 3,000 jobs | WOSU and PBS reports, 2022-01-21 (Intel's page blocks automated checks) |
| `siemens-pomona-ca-2025` | "initial" investment $285M | removed | $285M was the two-site total, not an earlier figure for Pomona |
| BlueOval SK, Ultium Lansing, Samsung SDI–GM | revised with no initial figures | initial figures filled (Samsung SDI: "more than $3 billion", recorded as $3B) | Unchanged by the revision (ownership or product changes), per the register notes and the IEDC release |

A test now requires every revised figure to carry a revision date and an initial value
(`test_register_revised_figures_carry_a_revision_date`).

**Still open (leads, not proven errors):**

- `hapag-lloyd-hq-dunwoody-2021` is marked `primary_verified`, but its company page blocks automated access, so only
  the news source could be read.
- Three PDF sources (Kubota and Intel among them) were not read: no PDF reader is available without a new
  dependency. Both events now also cite readable pages.

## 2. County jobs and permits beside announced jobs (descriptive)

`uv run python scripts/expansion_outcomes.py --out docs/research/expansion-outcomes.json` compares each event's
county from the year before the announcement to 2025 (QCEW covered jobs; BPS permits). 78 events have both years.

- **Scale.** For the median event, announced jobs are 1% of the county's baseline covered jobs. Most announcements
  are too small to show in county totals, which agrees with the event study's minimum detectable effect of about 1%.
- **Seven events announce 10% or more of baseline county jobs:**

  | Event | Announced jobs as % of baseline | County job change by 2025 | Status |
  |---|---|---|---|
  | Rivian, Morgan County GA | 103% | +24% | under construction |
  | Hyundai Metaplant, Bryan County GA | 86% | +41% | operational |
  | Daikin, Waller County TX | 25% | +72% | operational |
  | Honda/LG, Fayette County OH | 21% | +14% | under construction |
  | Toyota battery, Randolph County NC | 12% | +7% | operational |
  | Wolfspeed, Chatham County NC | 11% | +28% | under construction |
  | BlueOval SK, Hardin County KY | 11% | +9% | delayed |

  These are the places where a county-level housing effect could be visible at all.
- **No attribution.** County job change has many causes, and announced jobs are company figures (unverified).
  Matched-control inference stays in the event study, which on the corrected panel found no significant association
  (owner decision 14).
