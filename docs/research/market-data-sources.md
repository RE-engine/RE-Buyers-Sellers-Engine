# Direct housing-market data sources: gap evaluation (2026-12-06)

Before this pass the engine had no direct supply, local employment, mortgage-rate or listing data. Demand and
seller-side questions were answered only from demographic proxies (ACS, PEP, IRS), mortgage originations (HMDA) and
FHFA prices. This page evaluates the candidates against the project constraints: $0, no paid keys, public and
legally usable data, aggregate geographies, provenance per release.

"Probed" means an HTTP request on 2026-12-06 from this machine returned the file. Terms are quoted from the
publisher's page as read that day; none of this is legal advice.

| Source | Measures | Geography | Frequency, lag | Terms | Cost, access | Reliability notes | Status |
|---|---|---|---|---|---|---|---|
| Census Building Permits Survey (BPS) | Units authorized by structure type | County (metros derived) | Annual county files (2025 file Last-Modified 2026-05-14); monthly and year-to-date files exist | Census open data, public domain | Free, no key | Estimates include imputation for non-reporting permit offices; permits are not starts or completions; counties with no permit office are absent | **Integrated**: 2014–2025, 3,073 counties, 393 metros (14–21 metros a year lack a complete set of members) |
| BLS QCEW open data | Covered jobs, establishments, wages | County, state, nation (metros derived) | Annual averages; quarterly slices about 5 months after the quarter | BLS public domain | Free, no key, one file per year for all areas | Place of work, not residents; revised annually; county totals are never suppressed in 2014–2025; CT uses planning regions from 2024 | **Integrated**: 2014–2025 annual. Quarterly not yet |
| Freddie Mac PMMS | Weekly U.S. 30- and 15-year fixed rates | Nation | Weekly (Thursday) | "Information from this document may be used with proper attribution. Alteration … is strictly prohibited." | Free download | National average contract rate, not a local or effective rate; not revised | **Integrated**: 1971-04-02 to 2026-12-03, 4,747 rows; values stored unaltered (rounded at 3 decimals to remove floating-point noise) |
| Realtor.com Economic Research | Active, new and pending listings; days on market; price reductions; list prices | County, metro, ZIP | Monthly, about two weeks after month end | The data page asks users to "attribute to Realtor.com Economic Research" when using the data. No explicit license for redistribution or commercial use was found | Free download (county history about 104 MB) | Listing-based (asking, not sold); publisher restates history; publisher `quality_flag` marks months with data changes | **Built, approval-gated**: transform and tests done; `approved: false` until the owner confirms the terms (owner decision 18) |
| Redfin Data Center | Sales, inventory, days on market | County, metro, ZIP | Weekly/monthly | Not reviewed in this pass | The S3 path tried returned 403 on 2026-12-06 | — | Not integrated; re-probe and review terms |
| Zillow Research (ZHVI, ZORI, inventory) | Value and rent indexes, inventory | Metro, county, ZIP | Monthly | Not reviewed in this pass | Free download | Model-based indexes | Not integrated; review terms first |
| HUD USPS vacancy, HUD FMR | Vacancy and rent benchmarks | Tract to county | Quarterly, annual | HUD API needs a token (`HUD_API_TOKEN`) | Free registration | — | Not integrated (needs a key: owner decision, like BLS P4) |
| FRED | Many series | Mostly national | Varies | API key required; third-party series carry their own terms | Free registration | — | Not integrated; PMMS is taken from the publisher instead |

## What is still missing

- **Closed sales and sale prices by county.** No free, clearly licensed source was found. FHFA indexes cover price
  change, not volume; HMDA covers mortgage-financed purchases only, a year late.
- **Listing data**, until owner decision 18. Without it, liquidity and seller pressure use the slower proxies
  described in [the market indices spec](../specs/market-indices.md).
- **Rents.** ACS gross rent is annual and lagged; HUD FMR needs a key.
- **Monthly permits.** The monthly and year-to-date county files would make supply timely; only annual files are
  ingested now.

## Provenance and release history

Each file is stored content-addressed under `data/raw/<source>/<release>/<sha256>` with a manifest, validated
(schema, survey year, county count, rate range) and promoted atomically. A revised file becomes a new release
version and never overwrites the old one. Availability for BPS and QCEW is the server Last-Modified of the bytes
held (strict policy). PMMS rows are available from their own release week, because each weekly figure is published
that day and is never revised (flag `available_from_release_week`).
