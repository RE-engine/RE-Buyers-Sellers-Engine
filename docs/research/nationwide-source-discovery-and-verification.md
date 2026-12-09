# Independent Nationwide Source Discovery, Licensing & Storage-Budget Verification

**Date:** 2026-12-07  
**Author:** Antigravity (Frontend & Independent Data Verification)  
**Scope:** Independent nationwide housing-market source discovery, commercial usability challenges against prior internal assessments, and sizing verification under the **53 GiB Mac disk constraint** (`>= 25 GiB` free at all times, `<= 20 GiB` combined new persistent dataset storage, `<= 8 GiB` combined temporary processing storage).

> **Important:** Nothing in this document modifies backend code or rebuilds shared snapshots. Downloadable public CSVs are **not** assumed to be commercially usable without explicit license verification.

---

## 1. Storage Budget & Acquisition Rules

| Constraint | Limit | Operational Consequence |
|---|---|---|
| Minimum free disk space | **25 GiB** at all times | Check `df -h` before every download or Parquet build |
| Combined new persistent storage | **20 GiB** | Prefer selective-column Zstd Parquet, partitioned by `geo_type`/`year` |
| Combined temporary processing storage | **8 GiB** | Stream ZIP/CSV transforms; never keep raw + uncompressed + intermediate copies simultaneously |
| Worktree isolation | **0 GiB** duplication | Never copy `data/` across `RE-Buyers-Sellers-Engine`, `RE-Nationwide-Backend`, and `RE-Nationwide-Frontend` |
| Large parcel / transaction sets | Staged only | Never download 100+ GiB nationwide parcel/deed dumps; prepare adapters and ingest selectively |

---

## 2. Independent Challenges to Prior Source Classifications

Reviewing [data-source-assessment.md](data-source-assessment.md), [market-data-sources.md](market-data-sources.md), [acquisition-plans.md](acquisition-plans.md), and [licensing.md](../licensing.md):

1. **Redfin Data Center — Challenge `"Terms to verify"` -> Commercially Blocked without License.**  
   Prior notes marked Redfin terms as *"to verify"* and noted an S3 `403`. Independent verification of Redfin Data Center terms confirms Redfin explicitly restricts Data Center downloads to **non-commercial purposes only** with mandatory attribution (*"Data provided by the Redfin Data Center"*), alongside general anti-scraping clauses. Even if an HTTP endpoint succeeds, Redfin **cannot** be shipped in a commercial product without a separate commercial data license.
2. **Realtor.com Economic Research — Challenge `"No stated license"` -> Personal / Non-Commercial Restriction.**  
   Prior notes state *"no explicit license for redistribution or commercial use was found."* Independent review of Move, Inc.'s Network Terms of Use shows network materials are restricted to **informational, personal, and non-commercial use**, and automated mass-ingestion/harvesting is prohibited without express written authorization (`economics@realtor.com`). This strengthens Owner Decision 18: keep `realtor_inventory` disabled (`approved: false`) until written commercial rights are executed.
3. **Zillow Research (ZHVI, ZORI, Inventory) — Challenge `"Free CSV download"` -> Bridge Interactive Required for Commercial Product Embedding.**  
   Zillow Research CSVs are free for analysis and attributed reporting, but embedding Zillow metrics at scale into a commercial software product or automated pipeline triggers Zillow Group's commercial distribution rules, which route developers to official data agreements via **Bridge Interactive**. Treat Zillow Research CSVs as **research/internal-only pending Bridge/Zillow commercial clearance**.
4. **ALFRED (St. Louis Fed) — Clarify Sub-County Limitation.**  
   ALFRED preserves release-by-release vintages for **national, state, and select CBSA** FHFA HPI series (requiring a free `FRED_API_KEY`), **not** for FHFA's developmental `ZIP3` or `ZIP5` files. Real-time vintage validation at ZIP/ZCTA level must rely on archiving successive annual FHFA workbooks directly.
5. **School Outcomes & Attendance Boundaries — Clarify Urban Institute ODC-By Licensing vs. Steering Gate.**  
   While **SABS 2015–16** is stale (over a decade old) and attendance zones + outcome premiums remain excluded by Owner Decisions 15 (D3), 16, and 23, harmonized federal NCES/CRDC/EDFacts series via the **Urban Institute Education Data Portal** carry an explicit **ODC-By v1.0** commercial-friendly attribution license if D3 is ever revised for non-steering aggregate context.

---

## 3. Comprehensive Nationwide Source Matrix

### 3.1 Official Federal Public-Domain & Open-Data Sources

| Category | Source | Access & Format | Geography & History | Cadence | Credentials | Licensing / Commercial Value | Est. Size (Compressed / Uncompressed) | Storage Budget Fit |
|---|---|---|---|---|---|---|---|---|
| **Demographics, Rents, Taxes, Tenure, Income** | **Census ACS 1-yr & 5-yr** (`www2.census.gov` summary files) | Public bulk `.dat` / table-based SF; REST API | Nation, State, Metro, Micro, County, School District, **ZCTA (5-yr, ~33,772 areas)**, **Tract (5-yr, ~85,396)**, Block Group; 2014–2025 | Annual | Optional API key (none for bulk) | U.S. Gov public domain; non-endorsement notice; **High commercial value** | Current core tables ~20–60 MB/release; selective ZCTA/tract Parquet ~150–400 MB/yr | **Fits easily** (selective columns + Zstd Parquet) |
| **Geometries** | **Census Cartographic Boundary Files (`GENZ`)** | Public ZIP Shapefiles / GeoPackage | Nation, State, County, CBSA, Micro, **ZCTA (1:500k)**, **Tract (1:500k)**, **Block Group (1:500k)**, School Districts | Annual | None | U.S. Gov public domain; **High commercial value** (viewport-tiled GeoJSON/FlatGeobuf) | ZCTA ~50–70 MB ZIP; Tract ~70–100 MB ZIP; BG ~90–110 MB ZIP (~350–700 MB GeoJSON total if partitioned) | **Fits** (store simplified partitioned by state/bbox; never load all into browser) |
| **Geometries (Full Detail)** | **Census TIGER/Line Shapefiles** | State/county ZIP Shapefiles | Unclipped full topology down to block; annual | Annual | None | U.S. Gov public domain | Tracts 1–15 MB/state; BG 2–35 MB/state; ZCTA ~1.1–1.3 GB national | **Use Cartographic (`GENZ`) for UI**; TIGER only selectively |
| **Price Indexes** | **FHFA HPI** (Master, Annual County, **ZIP3/ZIP5**) | Public CSV / XLSX | Nation, State, CBSA (1975–), County (2,795 counties, 1975–), **ZIP3 & ZIP5 developmental annual** | Quarterly / Monthly / Annual | None | U.S. Gov public domain; revises full history each release; **High commercial value** | Master CSV ~25 MB; County XLSX ~5 MB; **ZIP5/ZIP3 CSV/XLSX ~15–60 MB** | **Fits easily** |
| **Historical Vintages** | **ALFRED (St. Louis Fed)** | REST API (JSON/CSV) | National, State, select CBSAs (2008–); **no ZIP5** | Per release | Free `FRED_API_KEY` | Public API; **third-party series retain owner terms** (FHFA is Gov public domain) | <20 MB Parquet for national/state/metro FHFA vintages | **Fits easily** |
| **Mortgage Originations** | **HMDA (FFIEC / CFPB)** | National One-Year CSV ZIP + Data Browser API | Nation, State, Metro, County, **Tract**; 2018–2024+ | Annual (~6 mo lag) | None | U.S. Gov public domain (Reg C privacy-modified); excludes cash sales; **High value** | **~630–670 MB ZIP / ~2–3 GB CSV per year** (~150 MB aggregated tract/county Parquet) | **Staged streaming only** (extract selective columns, delete temp CSV immediately; max 1 yr temp = ~3 GB < 8 GB limit) |
| **Rental Benchmarks** | **HUD FMR & Small Area FMR (SAFMR)** | Yearly XLSX (no key); REST API (token) | County, FMR Area, **ZIP/SAFMR** (designated metros); FY1983–present | Annual | **None for XLSX**; free `HUD_API_TOKEN` for API | U.S. Gov public domain; 40th-percentile program rent standard (not market rent); **High value** | <10 MB XLSX / <5 MB Parquet per year | **Fits easily** |
| **Vacancy / ZIP Crosswalk** | **HUD-USPS ZIP Crosswalks** | REST API / Portal CSV-XLSX | ZIP-to-Tract, ZIP-to-County, ZIP-to-CBSA | Quarterly | Free `HUD_API_TOKEN` | U.S. Gov public domain; essential for mapping USPS ZIPs to Census tracts/counties | ~15–30 MB/quarter; ~10 MB Parquet | **Fits easily** |
| **Employment & Wages** | **BLS QCEW & LAUS** | QCEW open CSV; LAUS API v2 | County, Metro, State, Nation; 1990– / 2014– | Monthly (LAUS) / Quarterly (QCEW) | **LAUS full coverage needs `BLS_API_KEY`**; QCEW needs none | U.S. Gov public domain (BLS attribution); **High value** | ~200–400 MB/yr QCEW filtered industry 10; <50 MB Parquet | **Fits easily** |
| **Migration** | **IRS SOI Migration** | Bulk CSV | State, County (2011–2023) | Annual (~2 yr lag) | None | U.S. Gov public domain; tax-filer universe; `-1` suppression | ~10 MB/yr CSV | **Fits easily** |
| **School Geography & Enrollment** | **NCES EDGE GRF, CCD, Urban Institute Portal** | Bulk ZIP/CSV; Urban Institute REST API | School district (LEA) & school-level; 1986–present | Annual | None | NCES public domain; Urban Institute API **ODC-By v1.0** (commercial OK w/ attribution); **outcomes gated by D3** | <100 MB Parquet for EDGE/CCD enrollment | **Fits** (gated by Owner Decision P2 D1/D3) |
| **Attendance Boundaries** | **NCES SABS 2015–16** | Shapefile ZIP | Experimental 2015–16 national snapshot only | Discontinued | None | U.S. Gov public domain; **stale (2015–16) & blocked by D3/Item 23** | ~300 MB ZIP / ~800 MB uncompressed | **Excluded by policy** (D3/Item 23) |
| **Corporate Expansion Corroboration** | **USAspending.gov & SEC EDGAR (8-K / 10-K)** | Public REST APIs | Nationwide awards & CIK-linked public company filings | Daily / Real-time | None (SEC requires descriptive `User-Agent`) | U.S. Gov public domain; **High corroboration value** | Targeted CIK/award JSON <50 MB | **Fits easily** |

### 3.2 State, County, Commercial, Listing, Rental & Parcel Providers

| Category | Provider | Access & Format | Coverage & History | Cadence | Credentials / Cost | Licensing / Commercial Reality | Est. Size | Storage & Adapter Strategy |
|---|---|---|---|---|---|---|---|---|
| **Sales & Inventory** | **Redfin Data Center** | TSV/CSV downloads (`redfin.com/news/data-center/`; S3 403 observed) | Nation, State, Metro, County, ZIP, Neighborhood; 2012– | Weekly / Monthly | None ($0) | **NON-COMMERCIAL ONLY** + mandatory Redfin attribution; anti-scraping TOS | ~150–400 MB gzipped TSV / ~1–2 GB uncompressed | **Blocked for commercial deployment.** Prepare adapter only if commercial license obtained. |
| **Listings & DOM** | **Realtor.com Economic Research** | Public S3 CSVs (county/metro/ZIP history) | County, Metro, ZIP; 2016– | Monthly | None ($0); permission via `economics@realtor.com` | **Personal / non-commercial Network Terms**; automated harvesting barred w/o permission (Decision 18) | ~104 MB county CSV + ~400 MB ZIP CSV | **Disabled (`approved: false`)**. Parser already built; keep gated. |
| **Home Value / Rent Indexes** | **Zillow Research (ZHVI, ZORI, Inventory)** | Direct CSV downloads (`zillow.com/research/data`) | Nation, State, Metro, County, City, ZIP; 2000– / 2015– | Monthly | Free CSV; **Bridge Interactive agreement for commercial apps** | Free for attributed research/reporting; **commercial product embedding requires Bridge Interactive feed** | ~50–250 MB across ZIP/county/metro CSVs | **Needs Bridge / Zillow commercial review.** Adapter schema documented. |
| **Rental Benchmarks** | **Apartment List Rent Estimates** | Public CSVs | Nation, State, Metro, County, City; 2017– | Monthly | None ($0) | Free research/media use with attribution under Website Terms; verify commercial product reuse | ~10–30 MB CSV | **Fits easily** (low storage; verify commercial terms) |
| **MLS Listings** | **RESO Web API (Bridge Interactive, CoreLogic Trestle, Spark)** | OData REST / JSON | Regional per-MLS (~500+ U.S. MLSs) | Real-time / 15-min | MLS membership, vendor credentials, IDX/VOW/Analytics contracts; **$$$ per MLS** | Strict IDX/VOW/commercial analytics restrictions; no free public tier | Tens of GB per major metro full history | **Outside $0 budget.** Prepare normalized listing-aggregate UI adapter only. |
| **Nationwide Parcels** | **Regrid** | Bulk FileGDB/Parquet/GeoJSON (S3/Snowflake); Tile/Parcel API | 156M+ parcels, 3,231+ counties | Continuous / Monthly | Pro $10/mo (limited); **Enterprise bulk ~$25,000+/yr** | Proprietary schema v16+; strict commercial redistribution licensing | **50–300+ GiB** nationwide bulk | **EXCEEDS 20 GiB BUDGET & $0 BUDGET.** Document schema adapter; never download bulk. |
| **Property Deeds & Assessments** | **ATTOM Property Data** | REST API (JSON/XML) & custom bulk feeds | 158M+ properties, historical deeds/mortgages/tax/AVMs | Daily / Monthly | Enterprise quote-based pricing (**$$$**) | Proprietary aggregation; commercial embedding quoted per call/use case | **100+ GiB** nationwide bulk | **EXCEEDS 20 GiB BUDGET & $0 BUDGET.** Document API adapter; never download bulk. |
| **Statewide Open-Data Parcels & Sales** | **Florida DOR (NAL/SDF/GIS), NYS GIS, TX TNRIS, NC OneMap, WA, NYC DOF/PLUTO, Cook County** | State/county portals (ZIP CSV/TXT/Shapefile/FGDB/Socrata API) | State- or county-specific (e.g., FL 10.8M parcels; NYC ~850k lots + rolling sales) | Annual / Quarterly | None ($0) | Public records (e.g., FL Ch. 119 public domain w/ statutory redactions); **heterogeneous schemas**; PII/owner-name redaction required in UI | **1–15 GiB per large state** (FL NAL+SDF+GIS ~6–12 GiB raw; NYC PLUTO+Sales <300 MB) | **Staged selective-column ingestion only.** Never bulk-ingest multiple multi-GB states simultaneously on 53 GiB disk. |
| **Subsidies & Incentives** | **Good Jobs First Subsidy Tracker** | Web explorer; bulk restricted to subscribers/researchers | 670,000+ state/local/federal awards w/ CIK/ISIN | Quarterly | Subscriber / researcher agreement | Restricted bulk redistribution under GJF Terms of Service | ~200–500 MB | **Corroboration reference only** unless licensed; pair with USAspending + SEC EDGAR. |

---

## 4. Storage-Budget Allocation & Next Priority Integrations

Within the **20 GiB persistent / 8 GiB temporary** cap:

1. **Tier 1 (Immediate, <1.5 GiB total persistent, Public Domain):**
   - **ACS 5-Year ZCTA & Tract selective-column Parquet** (housing value, gross rent, real estate taxes, income, tenure, vacancy, cost burden, mobility + MOEs): ~300–600 MB.
   - **Census Cartographic Boundaries (`GENZ`) ZCTA & Tract** (simplified GeoJSON/FlatGeobuf partitioned by state/tile): ~350–500 MB.
   - **FHFA Annual ZIP5 & ZIP3 HPI**: ~30 MB Parquet.
   - **HUD FMR & Small Area FMR (yearly XLSX)** + **HUD-USPS Crosswalk** (once `HUD_API_TOKEN` provided): ~30 MB Parquet.
   - **ALFRED National/State/CBSA FHFA Vintages** (once `FRED_API_KEY` provided): ~20 MB Parquet.
   - **BLS LAUS National Counties/Metros** (once `BLS_API_KEY` provided): ~50 MB Parquet.
2. **Tier 2 (Staged Streaming, <1 GiB persistent net, Public Domain):**
   - **HMDA Tract-Level & Multi-Year National Aggregates (2018–2023 + 2024):** Stream each ~650 MB ZIP one year at a time into a <2.5 GB temp extract, aggregate to county/metro/tract Parquet (~150 MB/yr), and **immediately delete temp files** after verification (`< 3 GiB` peak temp, well under 8 GiB limit).
3. **Tier 3 (Deferred / Exceeds Budget or Blocked):**
   - **Nationwide Parcels (Regrid / ATTOM / multi-state rolls):** Exceeds both $0 and 20 GiB disk budget. Integration adapters and modular UI contracts are prepared in the frontend (`/parcels/`, `/transactions/`) so staged single-jurisdiction datasets (e.g., NYC PLUTO + Rolling Sales <300 MB, or individual authorized counties) can plug in cleanly without exceeding storage limits.
   - **Redfin / Realtor.com / Zillow:** Blocked pending commercial licensing clearance (Owner Decision 18 & commercial review).
