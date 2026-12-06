# 0004 Proposals for the blocked work

Date 2026-12-05. **Proposals for owner decision; nothing here is approved.** Every remaining item in the plan waits on one of the decisions below. Each one has options, the evidence behind it, a recommendation, and the work that follows an approval. All options stay within the $0 budget, aggregate research scope, sub-12-month property-value horizon and experimental labeling of forecasts.

| # | Decision | Recommendation | Unblocks |
|---|---|---|---|
| P1 | Corporate expansion event source (spec D1–D5) | Curated international-HQ events from public primary sources, research-only output | Expansion events and event-study results |
| P2 | School district sources and display (spec D1–D3) | Approve NCES CCD and Census relationship files; flag rather than exclude institutional districts; keep outcomes out | District change over time, enrollment, market rollups |
| P3 | National HMDA | Pinned national public LAR extract, one year first (**2024 done**) | HMDA beyond the sample counties |
| P4 | BLS API key | Register a free key under a project address | LAUS for every county and metro |
| P5 | Index and scoring policy | No composite score; keep descriptive signals, peers and segments | Closes Task 10 indices |
| P6 | Frontend stack | Approve decision 0003 as the working stack | Formal close of Task 7 |

## P1. Corporate expansion (spec D1–D5)

### Evidence: how many events the event study needs

`backend/app/intelligence/power.py` measures this on the real panels of the current snapshot. It does not use any event data. Random real metros get a known synthetic level shift from a random period onward. The unchanged event study then runs. The tables show the share of 200 trials with p < 0.05 and the correct sign. The "no effect" column is the false-positive rate and should sit near 5%.

Run on snap-91d89872f4c90d81 with seed 20261205 (`uv run python -m backend.app.intelligence.power`):

**House prices**: `fhfa_hpi_at_nsa` (373 metros, 2000Q1–2026Q3), change over 4 quarters after the event against 4 quarters of pre-period matching.

| Events | no effect (false positives) | +1% (log 0.01) | +2% (log 0.02) | +5% (log 0.05) |
|---|---|---|---|---|
| 10 | 4% | 16% | 52% | 99% |
| 20 | 8% | 30% | 80% | 100% |
| 40 | 6% | 45% | 96% | 100% |
| 80 | 6% | 78% | 100% | 100% |

Spread of the estimate under no effect (SD, percent): 10 events 0.92, 20 events 0.73, 40 events 0.52, 80 events 0.36

**Population**: `pep_population` (382 metros, 2010-07-01–2019-07-01), change over 2 years after the event against 2 years of pre-period matching.

| Events | no effect (false positives) | +0.25% (log 0.0025) | +0.5% (log 0.005) | +1% (log 0.01) |
|---|---|---|---|---|
| 10 | 6% | 14% | 40% | 88% |
| 20 | 7% | 20% | 57% | 96% |
| 40 | 4% | 32% | 88% | 100% |
| 80 | 8% | 62% | 100% | 100% |

Spread of the estimate under no effect (SD, percent): 10 events 0.30, 20 events 0.24, 40 events 0.15, 80 events 0.12

**Reading.** False positives stay near the nominal 5% (4–8% over 200 trials, where the simulation error alone is about ±1.5 points), so the placebo p-value is honest on real panels. A 5% price shift is found with 10 events. A 2% shift needs about 20 events for 80% power and 40 for 96%. A 1% shift is not reliably found even with 80 events (78%). Population shifts of 0.5% over two years need about 40 events, and 0.25% is out of reach below 80. The existing warning below 20 events matches the 80% point for a 2% price effect. A source that yields fewer than 20 dated, geocoded international-HQ events in the sample states can only detect very large effects. These are best-case numbers: the simulated events fall on random metros and dates, while real announcements cluster in growing metros and years, which makes matching harder and the controls fewer. All of this is a simulation of the method on synthetic effects; it says nothing about any real company or place.

### Options

- **D1 event source.**
  - **(a) Curated register.** A named analyst records international-HQ announcements from primary sources such as state economic development releases and company releases, using the existing `ExpansionEvent` contract with its evidence links and lifecycle. This costs $0 and is slow, but every event is checked.
  - **(b) SEC EDGAR full-text search.** Covers SEC registrants only. It needs the D2 contact header, and filings rarely name a county.
  - **(c) Aggregates only.** Use the BEA new FDI and affiliates data, by state and year, as context without events. This needs no curation but cannot support an event study.
- **D2 EDGAR contact.** Needed only for option (b). No address is sent unless the owner provides one for this purpose.
- **D3 scope.** International headquarters only, as in the PRD, or domestic expansions too. Domestic events would roughly double the curation load.
- **D4 announced jobs and investment.** Show them as "company-announced, unverified" with the source link, or do not show them.
- **D5 UI exposure.** Keep event-study output research-only, in docs and the API under a research flag, or show it in the UI with the "association only" warning.

**Recommendation.** Choose D1 (a), seeded from state economic development releases for the sample states, and D3 international only. Choose D4 "show as company-announced, unverified", and D5 research-only until at least 40 events are recorded, the point where a 2% price effect is detected 96% of the time. Do not choose D2 unless (b) is chosen. After approval, the work is a curation CSV with validation against the existing contract, an ingest path, and an event-study report job. The method is already tested.

## P2. School districts (spec D1–D3)

- **D1 sources.** NCES Common Core of Data district membership and the Census school district relationship files are both free federal downloads. Approval unblocks:
  - B1, change over time, by marking unchanged districts as comparable across boundary vintages;
  - B2, enrollment;
  - B4, district-to-county and metro rollups.
  
  B3, attendance zones, stays blocked: there is no national public source.
- **D2 institutional populations.** The real Texas example in the spec shows military-base districts topping the mobility rankings. The options:
  - **(a) Flag.** Keep the district ranked and add a visible "large institutional population" flag. The test would use the armed-forces share of the population aged 16 and over (ACS B23025_006, already ingested) and the group-quarters share (ACS B26001, same source and terms, one table to add).
  - **(b) Exclude.** Drop flagged districts from rankings, but keep them in profiles.
  - **(c) Do nothing.**
- **D3 outcomes.** Keep test scores, ratings and outcomes out of scope because of the steering risk.

**Recommendation.** Approve D1. Choose D2 (a) with a 10% threshold on either share, shown on ranking rows and profiles. The owner can change the threshold. Confirm D3. After approval, the work is:
- ingest the relationship files and CCD membership with the existing manifest and validation path;
- add a comparability table across district vintages;
- add the B26001 table and the flag rule;
- extend signals and rankings, which already respect geography vintages.

## P3. National HMDA

**Today.** HMDA covers the sample counties from the aggregate endpoint. Decision 0001 requires a pinned public LAR extract and per-year schema checks before anything wider.

**The aggregates API is not a substitute.** It cannot apply the occupancy, reverse-mortgage, open-end and business-purpose filters the metrics use, so its counts would be a different metric under the same name.

**Cost.** The national 2023 snapshot is 630 MB compressed, from a HEAD request recorded in 0001. Seven years (2018–2024) would be roughly 4–5 GB compressed, an estimate scaled from 2023. Downloads are $0, and 66 GB of disk is free. The work is a streaming filter, never a full in-memory load, so peak memory stays bounded.

**Options.**
- **(a)** One year (2024) nationally, then add years after each passes schema checks.
- **(b)** All years 2018–2024 at once.
- **(c)** Stay with the sample counties.

**Recommendation.** (a). It proves the schema checks and the memory bound on one release before committing about 5 GB.

**Status (2026-12-05).** Option (a) was carried out on the session request that assigned it. The publisher's 2024 One Year file is pinned (sha256 `f1bc3e58…`, 666,476,625 bytes).
- **Coverage.** Every county (3,223), state, the nation, and 392 of 393 metros for 2024.
- **Cost.** 68 s and 380 MB for the one-time extraction.
- **Reconciliation.** The extraction matches the sample-county extracts exactly.
- **Other years.** Still pending, one file at a time, as above.

## P4. BLS API key

**Today.** Without a key, LAUS covers every state plus the sample markets, under the 25-requests-a-day limit.

**With a key.** A free registration raises the limit to 500 requests, 50 series and 20 years, enough for every county and metro in one refresh. Registration needs an email address, which counts as a credential decision under 0001.

**Recommendation.** Register under a project or role address rather than a personal one. Store it only in `BLS_API_KEY` in the local environment. It is never logged or committed; the fetcher already adds it to the request body only. Step-by-step registration, configuration and first-refresh instructions are in [bls-api-key.md](../bls-api-key.md); registration itself remains the owner's action.

## P5. Index and scoring policy

**The PRD.** It asks for a weighted buyer demand index.

**The current policy.** Signals are descriptive with no scores. That policy limits fair-housing and steering risk, and it avoids presenting arbitrary weights as findings.

**Options.**
- **(a)** No composite. Keep the signals, peer comparison and segments, which already answer "which markets look like this one".
- **(b)** A transparent percentile composite. It would use equal weights over listed, non-protected components, show every component, and be labeled descriptive and not predictive.
- **(c)** The PRD index with owner-set weights.

**Recommendation.** (a). Segments and peers now cover the comparison need. If the owner wants a sort key, take (b), never (c), and validate it against later outcomes the way the forecast ledger does before showing it.

## P6. Frontend stack

**Decision 0003** records Next.js 16 as a static export served by FastAPI, with Tailwind 4 and MapLibre 6. It has no external tiles and is marked proposed.

**Evidence since then:**
- 36 Playwright journeys on real data;
- 16 axe WCAG 2.1 A/AA scans across the pages, with no violations;
- reflow at 320 px;
- npm audit clean;
- one loopback process.

**Recommendation.** Approve it as the working stack. Reversal cost stays low: the UI is plain client pages over `/api/v1`.
