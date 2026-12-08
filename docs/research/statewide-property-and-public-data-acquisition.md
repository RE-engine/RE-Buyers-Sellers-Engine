# Independent Public-Data Acquisition Research: 50 States + D.C., Non-MLS Alternatives, Vintages & Storage Plan

**Date:** 2026-12-07  
**Author:** Antigravity (Frontend & Independent Data Discovery)  
**Machine-Readable Registry:** [nationwide_acquisition_registry.json](nationwide_acquisition_registry.json)  
**Storage Budget:** `>= 25 GiB` free disk at all times, `<= 20 GiB` combined new persistent storage, `<= 8 GiB` combined temporary processing storage.

> **Coordination Note for Claude Code:** This pass respects all datasets you already integrated in `alex/nationwide-backend` (`6e3eb67`, `9ea5ed3`, `cc91de0`)—including small-area ACS (`ZCTA`/`tract`/`block_group`), FHFA `ZIP5`/`ZIP3`/`tract` HPI, FHFA UAD appraisal aggregates, Gazetteer, and Census BPS `permit_office`—and focuses strictly on **remaining gaps**, **all 50 states + D.C. property/sales programs**, **zero-key MLS alternatives**, **unrevised FHFA vintage recovery**, **educational outcomes/boundaries**, and **overlooked federal datasets**.

---

## 1. Highest-Value Zero-Key Acquisitions Feasible Under the 20 GiB Budget

Contrary to the assumption that zero free recorded-sale-price or property-characteristic datasets exist, live HTTP and REST schema verification on **2026-12-07** confirmed **nine immediately actionable, zero-credential public-domain datasets** that fit comfortably within `~1.5 GiB` persistent Parquet using column-filtered streaming (`outFields` / `$select`) and PII removal:

| Priority | Dataset | Geographic Scope | Verified Fields Observed | Est. Parquet Footprint | Access Method & Status |
|---|---|---|---|---|---|
| **1A** | **Washington, D.C. Open Data (`DC_SALES` + `DC_CAMA_RES`)** | District of Columbia (`424,278` sales, `109,545` res. CAMA) | `PRICE`/`SALE_PRICE`, `SALEDATE`/`SALE_DATE`, `QUALIFIED`, `GBA`, `BEDRM`, `BATHRM`, `AYB`, `STORIES`, `USECODE`, `LANDAREA` | **~25–45 MB** | `HTTP 200` ArcGIS REST (`MapServer/57` & `25`), streamable via `outFields` + `resultOffset` |
| **1B** | **Maryland MD iMAP / SDAT Property Data** | **All 24 Maryland counties/Baltimore City (`2,395,737` rows)** | `TRADATE` (sale date), `CONSIDR1` (recorded sale price), `CONVEY1`, `YEARBLT`, `SQFTSTRC`, `NFMLNDVL`, `NFMIMPVL`, `NFMTTLVL`, `CT2020`, `BG2020` | **~180–320 MB** | `HTTP 200` ArcGIS REST (`MapServer/0`), streamable via `outFields` (strip `OWNADD*`) |
| **1C** | **New Jersey NJGIN MOD-IV Composite** | **All 21 NJ counties / 564 towns (`3,481,240` parcels)** | `DEED_DATE`, `SALE_PRICE`, `SALES_CODE`, `YR_CONSTR`, `BLDG_CLASS`, `LAND_VAL`, `IMPRVT_VAL`, `NET_VALUE`, `LAST_YR_TX`, `CALC_ACRE` | **~250–450 MB** | `HTTP 200` ArcGIS REST (`MapServer/0`), streamable via `outFields` (strip `OWNER_NAME`, `ST_ADDRESS`) |
| **1D** | **NYC DOF Rolling Sales + DCP PLUTO** | **All 5 NYC Boroughs (~857k lots + rolling sales)** | `sale_price`, `sale_date`, `residential_units`, `gross_square_feet`, `land_square_feet`, `year_built`, zoning, assessed value | **~90–180 MB** | `HTTP 200` Socrata CSV (`usep-8jbt.csv` & `64uk-42ks.csv`) with `$select` & `$limit`/`$offset` |
| **1E** | **Census New Residential Sales (`sold_cust.xls`) + SOC Microdata (`socXX.zip`)** | National + 4 Census Regions (1963–present / 1999–2024) | Monthly **new-home median/mean sale price**, **months' supply**, inventory for sale, sqft, beds/baths, time-to-sale | **~15 MB** | `HTTP 200` direct XLS/ZIP downloads; public domain |
| **1F** | **Census HVS (`histtabs.html`) + SOMA** | National, Regions, 75 MSAs (HVS); National/Region (SOMA) | **Median asking rent**, **median asking sale price**, quarterly vacancy, 3-month multifamily rental absorption | **~10 MB** | `HTTP 200` public domain tables |
| **2A** | **Montana MSDI Statewide CAMA + Parcels** | All 56 Montana counties | Verified FTP: `StatewideCama.zip` (`76.5 MB`), `MTParcels_GDB.zip` (`237.8 MB`) (non-disclosure state: no sale price) | **~120 MB** | `HTTP 200` direct FTP ZIP |
| **2B** | **Texas TxGIO StratMap Land Parcels (`CC0-1.0`)** | Texas counties (per-county ZIP API) | Verified `CC0-1.0` public domain per-county ZIPs (e.g., Dallas `235.6 MB`, Panola `8.0 MB`); non-disclosure (no sale price) | **Staged county-by-county** | `HTTP 200` `api.tnris.org` REST -> staged ZIP extract -> delete temp immediately |
| **2C** | **Urban Institute Education Data API (CCD & EDFacts)** | Nationwide school districts (`1986–present`) | Commercially usable **ODC-By v1.0** CCD enrollment/directory + EDFacts proficiency/graduation rates | **~85 MB** | `HTTP 200` REST JSON, zero API key (UI gated by Decision D3) |

---

## 2. State-by-State Audit Across All 50 States & Washington, D.C.

### Tier A — Statewide / Anchor Jurisdictions with Verified Recorded Sale Prices & Characteristics
1. **District of Columbia (`DC`):** `DC_SALES` (`424,278` rows) + `DC_CAMA_RES` (`109,545` rows) via `maps2.dcgis.dc.gov` (`HTTP 200`, ArcGIS REST streaming). Strip `SALE_CURR_OWNER`.
2. **Maryland (`MD`):** `MD_PropertyData/MapServer/0` (`2,395,737` rows across all 24 jurisdictions, `HTTP 200`) with `TRADATE`, `CONSIDR1`, `YEARBLT`, `SQFTSTRC`, `NFMTTLVL`, `CT2020`, `BG2020`. Strip `OWNADD*`/`OWNCITY`/`OWNERZIP`.
3. **New Jersey (`NJ`):** `Framework/Cadastral/MapServer/0` (`3,481,240` rows across 21 counties, `HTTP 200`) with `DEED_DATE`, `SALE_PRICE`, `SALES_CODE`, `YR_CONSTR`, `NET_VALUE`, `LAST_YR_TX`. Strip `OWNER_NAME`, `ST_ADDRESS`.
4. **New York City (`NY` anchor) + Cook County (`IL` anchor):** NYC Rolling Sales (`usep-8jbt.csv`, `HTTP 200`) + PLUTO (`64uk-42ks.csv`, `HTTP 200`); Cook County Assessor Socrata Open Data (`datacatalog.cookcountyil.gov`). Upstate NY (`NYS_Tax_Parcels_Public`) varies by county release policy (`FeatureServer` returned 500 on root check).
5. **Florida (`FL`):** FL DOR PTO (`floridarevenue.com/property/dataportal/Pages/default.aspx`, `HTTP 200`) publishes standardized NAL (assessments/characteristics) + SDF (recorded sales) + GIS polygons for all 67 counties under FL Stat. Ch. 119. **Caveat:** Direct SharePoint folder path returned `401` without browser session cookie, and full state raw files (`~6.5 GB`) require staged county-by-county ingestion to stay under the `8 GiB` temp cap.
6. **Massachusetts (`MA`), Connecticut (`CT`), Vermont (`VT`):** All three publish standardized municipal/statewide CAMA + sale-price/transfer datasets (`MassGIS` `LS_DATE`/`LS_PRICE`; `CT` Geodata `HTTP 200`; `VT` VCGI Grand List + Property Transfer Tax `HTTP 200`). Note: `mass.gov` info page returned `403` to automated UA, requiring direct S3/ArcGIS resource links or browser retrieval.
7. **Minnesota (`MN` MetroGIS / participating counties), Pennsylvania (`PA` Philadelphia/Allegheny), Nevada (`NV` Clark/Washoe):** Open-data anchor metros publish sale prices and characteristics, while non-metro counties remain fragmented.

### Tier B — Standardized Statewide Parcels & Assessments (No Recorded Sale Price or Non-Disclosure)
- **North Carolina (`NC`):** `NC1Map_Parcels/FeatureServer/0` (`HTTP 200`, `68` fields across all 100 counties: `parval`, `improvval`, `landval`, `structyear`, `saledate`; **no sale price field**; strip `ownname`/`mailadd`).
- **Montana (`MT`):** `StatewideCama.zip` (`76.5 MB`) + `MTParcels_GDB.zip` (`237.8 MB`) via direct FTP (`HTTP 200`). Non-disclosure state.
- **Wisconsin (`WI`):** SCO Statewide Parcel Map (`72/72` counties, `HTTP 200`, county ZIPs on `uwmadison.box.com`; assessments/class/acreage; separate WI DOR RETR for sales).
- **Texas (`TX`):** TxGIO StratMap (`CC0-1.0` public domain, per-county ZIPs via `api.tnris.org`, `HTTP 200`). Non-disclosure state.
- **Utah (`UT`):** UGRC SGID County Parcels + LIR (`HTTP 200`, non-disclosure state).
- **Arkansas (`AR`):** `gis.arkansas.gov` FeatureServer (`HTTP 200`, `39` fields incl. `assessvalue`, `impvalue`, `landvalue`, `totalvalue`; strip `ownername`).
- **Indiana (`IN`):** IGIO CKAN (`gisdata.in.gov`, `HTTP 200`), **Maine (`ME`)**, **New Hampshire (`NH` GRANIT)**, **Oklahoma (`OK` OKMaps)**.

### Tier C — Statewide Geometry / Parcel IDs Only (No Standardized Valuation or Sales)
- **Virginia (`VA`):** `VGIN VA_Parcels/MapServer/0` (`HTTP 200`, `VGIN_QPID`, `FIPS`, `PARCELID`, `SHAPE`).
- **Hawaii (`HI`):** `geodata.hawaii.gov/.../ParcelsZoning/MapServer/25` (`HTTP 200`, `18` fields: `tmk`, `county`, `island`, `gisacres`).
- **West Virginia (`WV`):** `services.wvgis.wvu.edu/.../WV_Parcels/MapServer/0` (`HTTP 200`, `CleanParcelID`, `COUNTY`, `CALC_ACRE`; strip `OWNER1`/`OWNER2`/`FullOwnerName`).
- **Delaware (`DE`):** FirstMap `PlanningCadastre` (`HTTP 200`).
- **Rhode Island (`RI` RIGIS)**, **Tennessee (`TN` Comptroller, excl. Shelby/Davidson/Knox)**, **Oregon (`OR` ORMAP geometries)**.

### Tier D — Fragmented County-Only / Restricted / Token-Gated
- **Washington (`WA`):** `gis.dnr.wa.gov/.../WADNR_PUBLIC_Cadastre_OpenData/MapServer` returned `499 Token Required`; `geo.wa.gov` open-data items vary by county.
- **Fragmented / Non-Statewide:** `AL`, `AK` (non-disclosure), `AZ` (partial ALRIS), `CA` (58 counties, no free statewide dump), `CO` (partial DOLA), `GA` (clearinghouse requires registration, partial), `IA`, `ID` (non-disclosure), `KS` (non-disclosure), `KY` (voluntary), `LA` (64 parishes, non-disclosure), `MI` (83 counties), `MO` (non-disclosure), `MS` (non-disclosure), `NE` (partial), `NM` (non-disclosure), `ND` (non-disclosure), `OH` (88 county auditors, `gis.ohio.gov` unreachable on probe), `SC` (46 counties), `SD`, `WY` (non-disclosure).

---

## 3. Selective Streaming & Column-Filtering Strategy (Staying Under 8 GiB Temp / 20 GiB Persistent)

1. **ArcGIS REST Paginated Column Streaming (DC, MD, NJ, NC, AR, VA, HI, WV):**
   - Query `resultOffset` + `resultRecordCount=maxRecordCount` with `returnGeometry=false` (or simplified centroid `DigXCord`/`DigYCord` first) and an explicit `outFields=` whitelist that **omits all owner/mailing PII fields at the HTTP boundary** before bytes are ever written locally!
   - Write chunks directly into Zstd-compressed Parquet partitioned by `(state_fips, county_fips)` — peak temp storage `< 50 MB`.
2. **Socrata Column-Filtered Streaming (NYC Rolling Sales, NYC PLUTO, Cook County):**
   - Use `$select=...&$limit=50000&$offset=...` to exclude unneeded administrative/owner columns and stream directly to Parquet.
3. **County-Partitioned ZIP Ingestion (Texas TxGIO, Florida DOR, Wisconsin SCO):**
   - Fetch one county ZIP at a time (`8–240 MB`), extract only needed CSV/DBF columns via Python/DuckDB, append to Parquet, and immediately delete the temp ZIP (`< 500 MB` peak temp).

---

## 4. Freely Accessible Alternatives to MLS, DOM, Inventory, Price Cuts & Sales

Because **Realtor.com** (Move, Inc. personal/non-commercial TOS, Decision 18), **Redfin Data Center** (explicitly non-commercial only, Decision N1), **Zillow Research** (403 on fetch; commercial software integration via Bridge Interactive), and **RESO Web API MLS feeds** (per-MLS contracts) remain gated/commercial, the engine can rely on **five public-domain MLS alternatives**:

1. **Census New Residential Sales (`sold_cust.xls`, `HTTP 200`):** Monthly new single-family **months' supply** (direct inventory/absorption proxy), houses for sale at end of period, and median/mean sale price (National + 4 Regions).
2. **Census SOC CHARS Microdata (`soc00.zip`–`soc24.zip`, `HTTP 200`):** Annual new single-family home characteristics and **months from start/permit to sale** (public-domain DOM-adjacent velocity metric for new builds).
3. **Census HVS (`histtabs.html`, `HTTP 200`):** Quarterly/annual **median asking rent** and **median asking sale price** for vacant units (National, Regions, 75 MSAs).
4. **Census SOMA (`tables.html`, `HTTP 200`):** Quarterly 3-month multifamily rental absorption rates and asking rents.
5. **FHFA UAD Appraisal Aggregates (already integrated by Claude) + Tier A State Sales (DC, MD, NJ, NYC):** Observed contract-to-appraisal ratios and real recorded arms-length deed prices in Tier A states.

---

## 5. Historical FHFA Vintages Without FRED Credentials

- **Probe Result on `alfredgraph.csv`:** Testing `https://alfred.stlouisfed.org/graph/alfredgraph.csv?id=USSTHPI&vintage_date=2015-01-01` **timed out** across both 18s and 25s probes on `2026-12-07` (likely St. Louis Fed rate-limiting or endpoint throttling).
- **Verified Accessible FHFA Files (`fhfa.gov/data/hpi/datasets`, `HTTP 200`):**
  - `hpi_master.csv` (`16.5 MB`), `hpi_at_tract.csv` (`85.7 MB`), `hpi_at_zip5.xlsx` (`37.9 MB`), `hpi_at_zip3.xlsx` (`1.8 MB`), `hpi_po_monthly_hist.xlsx` (`0.1 MB`).
  - `https://www.fhfa.gov/reports/house-price-index` returned `HTTP 200` (contains links to individual quarterly news-release reports/tables back to 2002, though complete historical back-series files are overwritten on `fhfa.gov`).
- **Recommendation:** Continue accruing the engine's own immutable release archive from `2026-12` onward as primary zero-key ground truth, and use `FRED_API_KEY` (or browser/retry download of `alfredgraph.csv` for key national/state series `USSTHPI`, `USPOPI`) only when verified reachable.

---

## 6. Educational Outcomes & School Attendance Boundaries

- **Urban Institute Education Data Portal (`educationdata.urban.org/api/v1/...`, `HTTP 200`, zero API key):** Licensed under **ODC-By v1.0** (commercially usable with attribution). Serves NCES CCD directory/enrollment (`count=1,239` TX districts verified) and **EDFacts** district-level standardized assessment proficiency & graduation rates (`count=1,148` verified for TX 2018 grade 8).
- **Stanford Education Data Archive (SEDA):** Nationally harmonized grades 3–8 test-score levels and growth, **but its Data Use Agreement prohibits commercial advantage or for-profit activities without explicit Stanford OTL clearance**.
- **School Attendance Boundaries:** No current free nationwide federal set exists beyond the discontinued experimental **2015–16 NCES SABS**. Individual state/district GIS hubs (e.g., NC, MN, TX, FL) publish scattered local catchment polygons with varying currency and licenses.
- **Governance:** Both educational outcome metrics and attendance zones remain **blocked by Owner Decisions 15 (D3), 16, and 23** due to fair-housing and steering exposure.

---

## 7. Overlooked Public-Data Sources Identified

1. **Census LEHD LODES8 (`lehd.ces.census.gov/data/lodes/LODES8/`, `HTTP 200`):** Block-level Origin-Destination (`od`), Residence (`rac`), and Workplace (`wac`) job/commute `.csv.gz` files (`tx_xwalk.csv.gz` = `11.4 MB`). Zero key, public domain, aggregable to Census tract/ZCTA/county.
2. **Census New Residential Sales (`sold_cust.xls`) + SOC CHARS (`socXX.zip`) + HVS (`histtabs.html`) + SOMA:** Verified `HTTP 200`, `< 25 MB` total, public domain, covering new-home prices, months' supply, asking rents, and multifamily absorption.
3. **CFPB Mortgage Performance Trends (`< 1 MB` county/metro/state CSVs):** County-level 30–89 day and 90+ day mortgage delinquency rates. Scripted fetch hit `403` WAF; browser/manual download yields `< 1 MB` CSVs with high risk-monitoring value.
4. **FEMA National Risk Index (NRI) & EPA Smart Location Database (SLD):** County/tract 18-hazard natural risk scores (`~120 MB` CSV) and block-group walkability/transit efficiency (`~200 MB` CSV). FEMA static URL returned `403` WAF (check ArcGIS Hub mirror); EPA SLD v3 URL moved/404 and needs current `edg.epa.gov` catalog link.

---

## Live Endpoint Verification Addendum (2026-12-07 Round 2)

Zero-disk HTTP metadata probes executed against state ArcGIS FeatureServers, Socrata, CARTO SQL, Census EITS, and FHFA NMDB endpoints confirmed:

| Jurisdiction / Source | Verified Endpoint | Status & Observed Schema / Count | Credentials | Notes |
|---|---|---|---|---|
| **Illinois (Cook County Assessor)** | `datacatalog.cookcountyil.gov/resource/5pge-nu6u.json` & `tx2p-k2g9.json` | HTTP 200 (`pin`, `class`, `nbhd`, `hd_sf`, `est_land`, `est_bldg`, `sale_date`, `doc_no`, `sale_price`) | None | Zero-key column-selective SoQL/CSV streaming |
| **Pennsylvania (Philadelphia OPA)** | `phl.carto.com/api/v2/sql` (`opa_properties_public`) | HTTP 200 (`583,739` rows, `max(sale_date)` `2026-10-26`) | None | Full SQL filtering; strip `owner_1`/`owner_2` PII and filter malformed legacy dates |
| **Indiana (IGIO Parcels)** | `gisdata.in.gov/server/rest/services/Hosted/Parcel_Boundaries_of_Indiana_Current/FeatureServer/0` | HTTP 200 (`maxRecordCount=2000`; `state_parcel_id`, `parcel_id`, `prop_add`, `prop_zip`, `dlgf_prop_class_code`, `county_fips`) | None | Column-selective ArcGIS streaming across all counties |
| **Vermont (VCGI VTPARCELS)** | `services1.arcgis.com/BkFxaEFNwHqX3tAw/.../FS_VCGI_OPENDATA_Cadastral_VTPARCELS_poly_standardized_parcels_SP_v1/FeatureServer/0` | HTTP 200 (`maxRecordCount=2000`; `SPAN`, `GLIST_SPAN`, `PROPTYPE`, `TOWN`, `TNAME`) | None | Standardized statewide cadastre joining to Grand List / PTTR |
| **Utah (UGRC Parcels_Utah_LIR)** | `services1.arcgis.com/99lidPhWCzftIe9K/.../Parcels_Utah_LIR/FeatureServer/0` | HTTP 200 (`maxRecordCount=2000`; `PARCEL_ID`, `TOTAL_MKT_VALUE`, `LAND_MKT_VALUE`) | None | Non-disclosure state: valuation & characteristics only, no recorded sale prices |
| **Virginia (VGIN VA_Parcels)** | `vginmaps.vdem.virginia.gov/.../VA_Parcels/FeatureServer/0` | HTTP 200 (`maxRecordCount=2000`; `VGIN_QPID`, `FIPS`, `LOCALITY`, `PARCELID`) | None | Geometry + FIPS parcel key statewide |
| **Census HVS / NRS Bulk vs. EITS API** | `census.gov/housing/hvs/data/histtabs.html`, `census.gov/construction/nrs/index.html` | Bulk HTML/Excel/CSV HTTP 200; `api.census.gov/data/timeseries/eits/*` returned `Missing Key` | Bulk: None / EITS API: Key | Use bulk Excel/CSV release downloads rather than EITS JSON API when operating credential-free |
| **FHFA NMDB Aggregate Statistics** | `fhfa.gov/data/national-mortgage-database-aggregate-statistics` | HTTP 200 | None | Quarterly LTV, note rate, credit score & delinquency across Nation, State & Top 100 CBSAs |

