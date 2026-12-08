# Known limitations (release candidate v3, 2026-12-06)

Limits a user, demo audience or buyer of this MVP should know. Each links to the decision or evidence behind it.

## Approval and commercial use

- **No owner decision is approved** ([matrix](owner-decision-matrix.md)).
  - Release scope, forecast targets, indices and display policies are labelled "proposed".
  - Nine decisions block a commercial deployment of the features they cover. None blocks an internal demo.
- **Realtor.com listing data is not fetched** (decision 18). There are no active listings, days on market or price
  cuts, and four index components are unavailable.
- **Gated research modules.**
  - Corporate expansion is research-only (403 by default). Its 87-event register has automated corroboration
    only (82 confirmed announcements, 5 reported only), no analyst review, and the event study finds no
    significant effect.
  - The school "premium" study is disabled. Home-value premiums by district are outside the spec and carry
    steering risk.
- **Attribution.** BLS and Freddie Mac PMMS require their attribution lines, which the API returns. Commercial
  use of PMMS should be checked against Freddie Mac's terms.

## Evidence and forecasting

- **Forecasts are experimental**, with retrospective evidence only.
  - FHFA revises its whole history each release, so backtests use revised data, and real-time accuracy may be
    lower. The ledger has no matured forecast yet; the first matures after FHFA's 2026Q4 release (early 2027).
  - Horizons are at most about 7 months. Population forecasts are research-only.
- **The negative findings stand:**
  - no index beats a price-momentum baseline at ranking later price change;
  - covariates did not beat momentum in pre-registered tests;
  - international migration ranks are negatively associated with later price change.

  The 2024+ holdout has been used and is not reused.
- **Associations are ecological.** County correlations describe areas, not households, and do not show cause.

## Data coverage

- **Geography.**
  - Nation, state, county, OMB 2023 metro and school districts only.
  - No tracts, ZCTAs, ZIP codes or parcels; no individual records by design.
- **ACS.**
  - Sampling error is large for small areas (graded; CV over 30% excluded by default).
  - The 1-year release covers areas of 65,000 people or more only.
  - Medians are capped: income $250,000+, home value $2,000,000+ (now $3,000,000+), rent $3,500+, taxes
    $10,000+. Capped values are flagged and left out of statistics.
- **Rent and taxes are not market measures.** Median gross rent is what sitting renters pay, including long
  tenancies. Taxes are owner-reported.
- **No sale prices or transaction counts.** FHFA is a repeat-sales index of conforming loans. HMDA counts loans,
  not sales, and misses cash purchases ([plans](research/acquisition-plans.md)).
- **BLS LAUS** covers states plus a sample without a registered key (decision 7).
- **FHFA has no publication date.** It is hidden in every as-of view until decision 9.
- **Series breaks.** County changes (Connecticut 2022) and the 2020 PEP base break series. Nothing is spliced.

## Operations

- **Local, single-machine only.** Loopback bind, no authentication for reading, no hosting or scheduled jobs
  configured.
- **The fresh-install check from a clean clone has one open item:** the BLS keyless quota on 2026-12-06.
- **Census Data API** requests now need a key. The engine uses the summary files, which do not.
