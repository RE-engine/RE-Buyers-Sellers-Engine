# Corporate expansion register: source corroboration and county outcomes (2026-12-06)

Two read-only checks of the 87-event register (`configs/intelligence/corporate_expansion_events.json`, unchanged).
Neither replaces the analyst verification that owner decision 14 (P1 D5) requires.

## 1. Do the cited pages say what the register says?

`uv run python scripts/verify_expansion_sources.py --out docs/research/expansion-verification.json` fetched each of
the 148 cited pages once, on 2026-12-07 UTC. A page *corroborates* an event when it names the organization and
either states the announced job count or names the place.

| Fetch outcome | Pages |
|---|---|
| Read | 131 |
| Blocked automated access (401/403/429/503) | 13 |
| Not HTML (PDF and similar; not read) | 3 |
| Network error | 1 |

| Classification | Events | Rule |
|---|---|---|
| Confirmed announcement | 78 | A company, government or regulatory page corroborates it |
| Reported only | 5 | Only news pages corroborate it (Kore Power, Hapag-Lloyd, Meyer Burger, Airbus Mobile, ABB Auburn Hills), or the register status is `reported` (Airbus) |
| Unverified in this run | 4 | No cited page corroborated it |

**For the analyst (leads, not proven errors):**

- `tokyo-electron-austin-rd-2025`: the cited Texas governor's page (`gov.texas.gov/news/P1063`) loads but does not
  name Tokyo Electron. Check the citation.
- `hyundai-metaplant-bryan-ga-2022` and `astrazeneca-albemarle-va-2025`: the company pages name the company but
  neither the register's job figure nor its place. Either the figure comes from another source, which should be
  cited, or the pages render that text with JavaScript.
- `kubota-na-hq-grapevine-2015`: the only source is a PDF, which this check does not read.
- `hapag-lloyd-hq-dunwoody-2021` is marked `primary_verified`, but its company page blocks automated access, so only
  the news source could be read.

## 2. County jobs and permits beside announced jobs (descriptive)

`uv run python scripts/expansion_outcomes.py --out docs/research/expansion-outcomes.json` compares each event's
county from the year before the announcement to 2025 (QCEW covered jobs; BPS permits). 78 events have both years.

- **Scale.** For the median event, announced jobs are 1% of the county's baseline covered jobs. Most announcements
  are too small to show in county totals, which agrees with the event study's minimum detectable effect of about 1%.
- **Seven events announce 10% or more of baseline county jobs:**

  | Event | Announced jobs as % of baseline | County job change by 2025 | Status |
  |---|---|---|---|
  | Rivian, Morgan County GA | 103% | +24% | under construction |
  | Hyundai Metaplant, Bryan County GA | 90% | +41% | operational |
  | Daikin, Waller County TX | 25% | +72% | operational |
  | Honda/LG, Fayette County OH | 21% | +14% | under construction |
  | Toyota battery, Randolph County NC | 12% | +7% | operational |
  | Wolfspeed, Chatham County NC | 11% | +28% | under construction |
  | BlueOval SK, Hardin County KY | 11% | +9% | delayed |

  These are the places where a county-level housing effect could be visible at all.
- **No attribution.** County job change has many causes, and announced jobs are company figures (unverified).
  Matched-control inference stays in the event study, which on the corrected panel found no significant association
  (owner decision 14).
