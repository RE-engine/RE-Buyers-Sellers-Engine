# Detailed Acquisition Specifications: High-Value Recorded Sales, Statewide Parcels, FHFA NMDB & Archived Vintages

**Scope:** Part C Technical Acquisition Specifications for Claude Code / Pipeline Engineering (`alex/nationwide-frontend` independent verification, 2026-12-07).  
**Constraints:** `>= 25 GiB` free disk space, `<= 20 GiB` combined persistent dataset storage, `<= 8 GiB` temporary processing storage, zero credentials required, PII stripped before network transfer or storage (`FORBIDDEN_FIELDS`).

---

## 1. Cook County, Illinois — Recorded Parcel Sales (`wvhk-k5uv`)

- **Primary Endpoint:** `https://datacatalog.cookcountyil.gov/resource/wvhk-k5uv.json` (CSV stream: `.csv`)  
- **Companion Parcel Universe:** `https://datacatalog.cookcountyil.gov/resource/tx2p-k2g9.json`  
- **Observed Count & Coverage:** **`2,716,366` rows** (`1971-09-15` through `2026-10-30`). *(Do not use legacy modeling file `5pge-nu6u`, which stops at `2019-12-31`.)*  
- **License & Authorization:** Cook County Assessor's Office Open Data (public government records, no commercial restriction or key required; verify `datacatalog.cookcountyil.gov` terms before enabling `approved: true`).  
- **Pagination Strategy:** Socrata SoQL cursor paging via `$order=row_id ASC&$limit=50000&$offset=...` or keyset `$where=row_id > '{last_id}'`.  
- **Required Field Mapping (`$select` to Omit PII at Source):**
  - **Select:** `pin`, `year`, `township_code`, `nbhd`, `class`, `sale_date`, `is_mydec_date`, `sale_price`, `doc_no`, `deed_type`, `mydec_deed_type`, `is_multisale`, `num_parcels_sale`, `sale_filter_same_sale_within_365`, `sale_filter_less_than_10k`, `sale_filter_deed_type`, `row_id`
  - **Refuse / Omit:** `seller_name`, `buyer_name`  
  - Canonical map: `document_id = doc_no`, `parcel_id = pin`, `sale_date = sale_date[:10]`, `sale_price = float(sale_price)`, `property_class = class` (`2xx` = residential 1–6 units/condo; exclude `3xx` industrial/apartment >6 units & `5xx` commercial from residential KPIs).
- **Filtering & Duplicate / Multi-Parcel Rules:**
  - Exclude multi-parcel transfers (`is_multisale = true` or `int(num_parcels_sale) > 1`) from per-parcel price medians.
  - Exclude `sale_price < 1000` (nominal) and flag `sale_filter_less_than_10k`, `sale_filter_deed_type`, `sale_filter_same_sale_within_365` (`non_market` when quit-claim/executor/correction indicated by `mydec_deed_type`).
  - Deduplicate by `(doc_no, pin)`.
- **Storage Estimate:** **~420 MB CSV / ~85 MB Zstd Parquet** (columns filtered; zero spatial geometry in sales table).

---

## 2. Allegheny County (Pittsburgh), Pennsylvania — Real Estate Sales (`WPRDC`)

- **Primary Endpoint:** `https://data.wprdc.org/api/3/action/datastore_search?resource_id=5bbe6c55-bce6-4edb-9d04-68edeb6bf7b1` (Bulk CSV dump: WPRDC CKAN resource URL)  
- **Observed Count & Coverage:** **`509,114` rows** (observed live via CKAN `total`, historical + current).  
- **License & Authorization:** **`Creative Commons CCZero (CC0)`** verified via CKAN `package_show?id=real-estate-sales`. Zero commercial or redistribution restrictions.  
- **Pagination Strategy:** Single bulk compressed CSV download (~95 MB) or CKAN Datastore `limit=32000&offset=...` / SQL `datastore_search_sql`.  
- **Required Field Mapping:**
  - `PARID` -> `parcel_id` (county FIPS `42003`)
  - `RECORDDATE` -> `recorded_date`, `SALEDATE` -> `sale_date`
  - `PRICE` -> `sale_price`
  - `DEEDBOOK` + `DEEDPAGE` -> `document_id`
  - `SALECODE`, `SALEDESC` -> `transfer_type` (`SALECODE = 'H'` / `SALEDESC = 'MULTI-PARCEL SALE'` -> `excluded_multi_parcel`; `'0'` / `'VALID SALE'` -> `arms_length`; love & affection / family / nominal -> `non_market`).
  - `INSTRTYP`, `INSTRTYPDESC`, `SCHOOLCODE`, `MUNICODE`, `PROPERTYZIP`
- **Filtering & Cleaning:**
  - Sample live inspection confirmed `$1.00` nominal sales tagged with `SALECODE: 'H'` (`MULTI-PARCEL SALE`). Apply standard `< $1,000` + `SALECODE` validity filter and deduplicate by `(DEEDBOOK, DEEDPAGE, PARID)`.
- **Storage Estimate:** **~95 MB CSV / ~22 MB Zstd Parquet**.

---

## 3. Massachusetts — Statewide Level 3 Tax Parcels & Last Sale (`MassGIS`)

- **Primary Endpoint (WAF-Free Streaming):** `https://services1.arcgis.com/hGdibHYSPO59RG1h/arcgis/rest/services/Massachusetts_Property_Tax_Parcels/FeatureServer/0`  
  *(Bypassed `mass.gov` HTTP 403 WAF; verified live HTTP 200).*  
- **Observed Count & Coverage:** **`2,560,119` parcels** across **all 351 Massachusetts cities/towns** (state FIPS `25`).  
- **License & Authorization:** Commonwealth of Massachusetts / MassGIS public domain with attribution (verify exact MassGIS AGOL item terms page in browser before `approved: true`).  
- **Pagination Strategy:** ArcGIS FeatureServer `query` with `where=OBJECTID > {max_oid}&orderByFields=OBJECTID ASC&resultRecordCount=2000&returnGeometry=false&f=json` (or paginated by `TOWN_ID = 1..351`!). Setting `returnGeometry=false` slashes payload by >85%.  
- **Required Field Mapping (`outFields` Strict PII Exclusion):**
  - **Request `outFields`:** `OBJECTID,MAP_PAR_ID,LOC_ID,TOWN_ID,PROP_ID,BLDG_VAL,LAND_VAL,OTHER_VAL,TOTAL_VAL,FY,LOT_SIZE,LOT_UNITS,LS_DATE,LS_PRICE,LS_BOOK,LS_PAGE,USE_CODE,USE_DESC,YEAR_BUILT,BLD_AREA,RES_AREA,UNITS,STYLE,NUM_ROOMS,STORIES,ZIP,Shape__Area`
  - **Refuse / Never Request:** `OWNER1`, `OWN_ADDR`, `OWN_CITY`, `OWN_STATE`, `OWN_ZIP`, `OWN_CO`
  - Canonical map: `parcel_id = LOC_ID`, `sale_date = YYYYMMDD -> YYYY-MM-DD (LS_DATE)`, `sale_price = LS_PRICE` (`last_sale_per_parcel` history type!), `assessed_value = TOTAL_VAL`.
- **Filtering & Cleaning:**
  - `LS_PRICE`/`LS_DATE` hold **last sale per parcel** (same historical rule as MD SDAT and NJ MOD-IV: publish **latest complete covered year only** with flag `last_sale_per_parcel`).
  - Live probe confirmed new construction rows can have `BLD_AREA = 0` or `RES_AREA = 0`; treat `<= 0` sqft as `null` before computing median price per sqft or median building sqft.
- **Storage Estimate:** **~480 MB JSON streamed / ~90 MB Zstd Parquet** (without polygon geometry).

---

## 4. Philadelphia, Pennsylvania — OPA Property & Transfer Records (`CARTO`)

- **Primary Endpoint:** `https://phl.carto.com/api/v2/sql` (`opa_properties_public`)  
- **Observed Count & Coverage:** **`583,739` rows**, latest observed `sale_date = 2026-10-26` (county FIPS `42101`).  
- **License & Authorization:** City of Philadelphia Open Data (`phila.gov/terms-of-use/`, verified HTTP 200; requires Philadelphia disclaimer & attribution review before enabling `approved: true`).  
- **Pagination Strategy:** CARTO SQL API keyset pagination via `SELECT ... FROM opa_properties_public WHERE cartodb_id > {last_id} ORDER BY cartodb_id ASC LIMIT 10000` (with `&format=csv` streaming support!).  
- **Required Field Mapping (`SELECT` Exclusion of PII):**
  - **Select:** `cartodb_id,parcel_number,sale_date,sale_price,book_and_page,market_value,assessment_date,total_livable_area,total_area,year_built,category_code,category_code_description,census_tract,zip_code,geographic_ward,number_of_bedrooms,number_of_bathrooms`
  - **Refuse / Omit:** `owner_1`, `owner_2`, `mailing_address_1`, `mailing_address_2`, `mailing_street`, `mailing_city_state`, `mailing_zip`
  - **Geo Key Note:** `census_tract` is a short code (e.g. `'341'`) inside Philadelphia (`42101`); normalize to 11-digit GEOID or map against Philadelphia tract table.
- **Filtering & Cleaning:**
  - Live query detected corrupted historical `sale_date` outliers (`"206-04-22T04:56:02Z"`). Enforce `sale_date >= '1900-01-01' AND sale_date <= current_date` plus `last_sale_per_parcel` handling.
- **Storage Estimate:** **~180 MB CSV / ~38 MB Zstd Parquet**.

---

## 5. King County (Seattle), Washington — Recorded Sales & Parcels (`ArcGIS REST`)

- **Endpoints:**
  - Sales (`last 3 years`): `https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/3`
  - Parcels: `https://gismaps.kingcounty.gov/arcgis/rest/services/Property/KingCo_PropertyInfo/MapServer/2`
- **Observed Count & Coverage:** **`110,789` recent 3-year property sales** (verified HTTP 200 `returnCountOnly=true`; `maxRecordCount=1000`, county FIPS `53033`).  
- **License & Authorization:** King County GIS Terms of Use (`kingcounty.gov/en/shared-topics/about-king-county/website/terms-of-use`, verified HTTP 200; commercial use / redistribution terms must be signed off by owner under Decision N3).  
- **Pagination Strategy:** ArcGIS keyset pagination using `ExciseTaxNum` / `OBJECTID` (`resultOffset`/`resultRecordCount=1000` or `PIN` range chunks with `returnGeometry=false`).  
- **Required Field Mapping (`outFields` Strict PII Exclusion):**
  - Sales (`/MapServer/3`): `PIN,ExciseTaxNum,SaleDate,SalePrice,RecNumber,RecVolume,RecPage,PlatNumber,PlatType` (**never request** `Sellername`, `selleradd1`). Note `SaleDate` arrives as UNIX epoch milliseconds (`1777334400000` -> UTC ISO date).
  - Parcels (`/MapServer/2`): `PIN,MAJOR,MINOR,ZIP5,CTYNAME,LOTSQFT,APPRLNDVAL,APPR_IMPR,Shape` (`ZIP5` -> parcel attribute, never joined as ZCTA; assessed land + improvement summed for total assessed value).
- **Filtering & Cleaning:** Multiple parcels sharing one `ExciseTaxNum` indicate a multi-parcel transfer -> flag and exclude `count(*) > 1 by ExciseTaxNum` from single-parcel median prices (`document_id = ExciseTaxNum`).
- **Storage Estimate:** **~35 MB JSON / ~8 MB Parquet** for sales; **~105 MB / ~25 MB Parquet** for parcels (without polygon geometry).

---

## 6. Minnesota Twin Cities — Regional Parcels & Sales (`MetroGIS / MnGeo`)

- **Primary Endpoint:** `https://services.arcgis.com/wMZT8kNwa6tOxhKg/arcgis/rest/services/Open_Data_Parcels/FeatureServer/0` (plus full 7-county MetroGIS / statewide MnGeo GeoPackage ZIPs at `gisdata.mn.gov`).  
- **Observed Count & Coverage:** Verified HTTP 200 on **`48,136`** FeatureServer rows (sample / Carver & regional counties, plus full Twin Cities MetroGIS coverage across 7 counties on `gisdata.mn.gov`).  
- **License & Authorization:** Minnesota Geospatial Commons / MetroGIS participating counties (`public_domain_mn_commons_open_counties`, zero credentials; county-level redistribution varies where counties opt out).  
- **Pagination Strategy:** ArcGIS `OBJECTID > ...` with `returnGeometry=false` (or selective-column DuckDB extraction from MnGeo GeoPackage).  
- **Required Field Mapping (`outFields` PII Stripping):**
  - **Request `outFields`:** `OBJECTID,COUNTY_PIN,STATE_PIN,ZIP,CO_CODE,CO_NAME,ACRES_POLY,ACRES_DEED,EMV_LAND,EMV_BLDG,EMV_TOTAL,TAX_YEAR,MKT_YEAR,FIN_SQ_FT,YEAR_BUILT,NUM_UNITS,SALE_DATE,SALE_VALUE,DWELL_TYPE,HOME_STYLE,USECLASS1`
  - **Refuse / Strip:** `OWNER_NAME`, `OWNER_MORE`, `OWN_ADD_L1..4`, `TAX_NAME`, `TAX_ADD_L1..4`
  - Clean whitespace on fixed-width padded strings (`USECLASS1.strip()`), convert `SALE_DATE` epoch ms to ISO date, apply `last_sale_per_parcel` rule.
- **Storage Estimate:** **~18 MB FeatureServer Parquet** (~250 MB staged GeoPackage for all 7 Twin Cities counties -> ~60 MB selective-column Parquet).

---

## 7. FHFA National Mortgage Database (`NMDB`) Aggregate Statistics

- **Discovery URL:** `https://www.fhfa.gov/data/national-mortgage-database-aggregate-statistics` (15 public-domain ZIP files verified HTTP 200).  
- **Verified Primary Bundles (Zero Key, U.S. Federal Public Domain):**
  1. `nmdb-outstanding-mortgage-statistics-all-quarterly.zip` — **`3,725,496` bytes (`3.73 MB`)**, **`535,464` rows**, `2013Q1 .. 2026Q2`, 37 series (`AVE_INTRATE`, `AVE_MTMLTV`, `AVE_VANTAGESCR`, `PCT_INTRATE_LT_3`, etc.) across `National`, `Census Region`, `Census Division`, `State`, `Rural/Non-Rural`.
  2. `nmdb-mortgage-performance-statistics-all-quarterly.zip` — **`1,351,632` bytes (`1.35 MB`)**, **`261,856` rows**, `2002Q1 .. 2026Q2`, 4 series (`P3089DL`, `P90DL`, `PFORB`, `PFORECL`) across **`National`, `Census Region`, `Census Division`, `State`, `Metro`**, `Rural/Non-Rural`.
  3. `nmdb-new-mortgage-statistics-all-annual.zip` — **`21,117,737` bytes (`21.12 MB`)**, origination characteristics annually.
- **Verified CSV Schema:** `SOURCE, FREQUENCY, GEOLEVEL, GEOID, GEONAME, MARKET, PERIOD, YEAR, QUARTER, MONTH, SUPPRESSED, SERIESID, VALUE1[, VALUE2]`.  
- **Pagination / Streaming & Cleaning Rules:**
  - Single-shot HTTP ZIP read -> stream directly into DuckDB/Parquet (total compressed ~26 MB -> **~18 MB Zstd Parquet**).
  - Never conflate `SUPPRESSED = '1'` with `0`: map to `value = NULL`, `missing_reason = 'suppressed_by_source'`.
  - Keep `MARKET` as observation `category` (`all_mortgages`, `enterprise_acquisitions`, `government`, `other_conventional`) so conforming vs. FHA/VA rates are never mixed silently.

---

## 8. Archived Historical FHFA HPI Releases (`Internet Archive Wayback Machine`)

- **CDX Query Endpoints (Verified HTTP 200, Zero Key):**
  - 2014–2016 Schema: `https://web.archive.org/cdx/search/cdx?url=https://www.fhfa.gov/DataTools/Downloads/Documents/HPI/HPI_master.csv&collapse=digest&filter=statuscode:200&output=json`
  - 2024–2025 Schema: `https://web.archive.org/cdx/search/cdx?url=https://www.fhfa.gov/hpi/download/monthly/hpi_master.csv&collapse=digest&filter=statuscode:200&output=json`
- **Empirical Verification Results (2026-12-07 Probe):**
  - Confirmed **16+ distinct SHA-1 digests** (`20140712`, `20141012`, `20150106`, `20150423`, `20150804`, `20160229`, `20160806`, `20160901`, `20240607`, `20240930`, `20241122`, `20241127`, `20250224`, `20250228`, `20250614`, `20251209`).
  - File sizes grow smoothly (`91,711` lines / `~760 KB` gzipped in 2014 -> `125,638` lines / `~1.03 MB` gzipped in 2024). Note column difference: 2014 CSV carried `latitude, longitude`, dropped by 2024.
- **Critical Provenance & Archive-Timestamp Guardrail:**
  - Direct inspection proved **inconsistent HTTP origin headers**: `20140712060207` carried `X-Archive-Orig-Last-Modified: Wed, 25 Jun 2014 19:41:48 GMT` (17 days before capture), whereas `20240607134523` returned `X-Archive-Orig-Last-Modified: None`.
  - **Mandatory Rule:** **Never treat Wayback crawl timestamps as verified original publication dates.** Store `archive_captured_at` strictly separately from `available_from`:
    - Set `available_from` + `availability_basis = 'origin_last_modified_header'` **only** when `X-Archive-Orig-Last-Modified` is present or matched to an official FHFA release announcement date (`fhfa.gov/news/news-release`).
    - When neither exists, set **`available_from = NULL`** (`availability_basis = 'archive_crawl_unverified_pub_date'`) so strict as-of queries (`as_of`) exclude uncorroborated captures rather than risking look-ahead bias.
- **Pagination / Rate-Limit & Storage Estimate:** Fetch selectively (`id_` raw modifier, max 1 req / 2 sec with exponential backoff for transient timeouts) into one deduplicated Parquet vintage table using `(release_digest, level, place_id, yr, period)`: ~20 archived snapshots = **~120 MB raw / ~25 MB Parquet**.
