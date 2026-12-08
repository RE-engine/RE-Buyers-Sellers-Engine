import type { PropertyStatusJurisdiction } from "@/types/api";

export type AdapterIntegrationState = "integrated_v9" | "integrated_v11" | "integrated_v12" | "adapter_ready_v13";

export interface JurisdictionAdapterSpec {
  id: string;
  jurisdictionName: string;
  stateFips: string;
  coverageScope: string;
  sourceProduct: string;
  deedHistoryMode: "full_history" | "roll_year_file" | "latest_sale_per_parcel" | "rolling_window";
  armsLengthClassification: "source_coded" | "partial" | "unclassified_roll";
  hasSqftPpsf: boolean;
  /** False when the source omits assessor parcel identifiers or emits non-persistent sale-record IDs (e.g. CT). */
  hasPersistentParcelId?: boolean;
  defaultState: AdapterIntegrationState;
  storageEstimate: string;
  licenseAndPii: string;
  endpointNote: string;
}

export const JURISDICTION_ADAPTERS: JurisdictionAdapterSpec[] = [
  {
    id: "dc",
    jurisdictionName: "Washington, D.C. (OTR Sales + CAMA)",
    stateFips: "11",
    coverageScope: "District-wide (2000–2025 full history)",
    sourceProduct: "property_dc",
    deedHistoryMode: "full_history",
    armsLengthClassification: "source_coded",
    hasSqftPpsf: true,
    defaultState: "integrated_v9",
    storageEstimate: "~15 MB Parquet",
    licenseAndPii: "Public OTR/CAMA; owner names/addresses excluded",
    endpointNote: "Full deed history; `available_from=null` (withheld under strict as_of)",
  },
  {
    id: "fl",
    jurisdictionName: "Florida DOR (SDF + Tax Rolls)",
    stateFips: "12",
    coverageScope: "All 67 counties (2025 roll year)",
    sourceProduct: "property_fl",
    deedHistoryMode: "roll_year_file",
    armsLengthClassification: "partial",
    hasSqftPpsf: false,
    defaultState: "integrated_v9",
    storageEstimate: "~130 MB Parquet",
    licenseAndPii: "FL Dept. of Revenue public tax roll; PII stripped",
    endpointNote: "One roll year (`2025`); verified `available_from=2026-12-03`",
  },
  {
    id: "md",
    jurisdictionName: "Maryland SDAT Parcel Rolls",
    stateFips: "24",
    coverageScope: "All 24 counties (latest sale yr 2025)",
    sourceProduct: "property_md",
    deedHistoryMode: "latest_sale_per_parcel",
    armsLengthClassification: "unclassified_roll",
    hasSqftPpsf: true,
    defaultState: "integrated_v9",
    storageEstimate: "~45 MB Parquet",
    licenseAndPii: "MD SDAT Open Data; latest transfer per parcel only",
    endpointNote: "Latest-sale-only roll (`last_sale_per_parcel`; not multi-year history)",
  },
  {
    id: "nj",
    jurisdictionName: "New Jersey MOD-IV Tax Lists",
    stateFips: "34",
    coverageScope: "All 21 counties (latest covered yr 2024)",
    sourceProduct: "property_nj",
    deedHistoryMode: "latest_sale_per_parcel",
    armsLengthClassification: "unclassified_roll",
    hasSqftPpsf: false,
    defaultState: "integrated_v9",
    storageEstimate: "~40 MB Parquet",
    licenseAndPii: "NJ Treasury / MOD-IV public tax list; PII redacted",
    endpointNote: "Latest-sale-only roll (2024 on 2026 tax list)",
  },
  {
    id: "nyc",
    jurisdictionName: "New York City (DOF Sales + DCP PLUTO)",
    stateFips: "36",
    coverageScope: "5 NYC Boroughs (2016–2025 full history)",
    sourceProduct: "property_nyc",
    deedHistoryMode: "full_history",
    armsLengthClassification: "unclassified_roll",
    hasSqftPpsf: true,
    defaultState: "integrated_v9",
    storageEstimate: "~19 MB Parquet",
    licenseAndPii: "NYC Open Data (DOF/DCP); condo turnover omitted by lot rule",
    endpointNote: "Full DOF history; assessed value requires `residential AND assessed_total > 0`",
  },
  {
    id: "cook",
    jurisdictionName: "Cook County, IL Assessor Sales & Parcels",
    stateFips: "17",
    coverageScope: "Cook County (2000–2025 full history)",
    sourceProduct: "property_cook",
    deedHistoryMode: "full_history",
    armsLengthClassification: "source_coded",
    hasSqftPpsf: true,
    defaultState: "integrated_v11",
    storageEstimate: "Live in V11 snapshot",
    licenseAndPii: "Cook County Open Data; owner names/addresses stripped",
    endpointNote: "V11 integrated: complete multi-decade deed history (`2000–2025`)",
  },
  {
    id: "il",
    jurisdictionName: "Illinois Statewide PTAX-203 Declarations (excl. Cook)",
    stateFips: "17",
    coverageScope: "101 Illinois counties outside Cook (2015–2025 full history)",
    sourceProduct: "property_il",
    deedHistoryMode: "full_history",
    armsLengthClassification: "source_coded",
    hasSqftPpsf: false,
    defaultState: "integrated_v12",
    storageEstimate: "~32.7 MB raw CSV (~1.52M declarations)",
    licenseAndPii: "IL Dept. of Revenue PTAX-203 public declarations; no owner names stored",
    endpointNote: "V12 integrated: starts at each county's e-filing onset (`county_filing_onset`; `available_from=2026-12-08`)",
  },
  {
    id: "co_adams",
    jurisdictionName: "Adams County, Colorado Assessor Sales + Account Lookup",
    stateFips: "08",
    coverageScope: "Adams County (08001, 2000–2025 full history)",
    sourceProduct: "property_co_adams",
    deedHistoryMode: "full_history",
    armsLengthClassification: "source_coded",
    hasSqftPpsf: false,
    defaultState: "integrated_v12",
    storageEstimate: "9.7 MB sales + 3.2 MB values CSV (~771.8k rows)",
    licenseAndPii: "CC BY 4.0 (Adams County Assessor); grantor/grantee redacted; C.R.S. docfee verified",
    endpointNote: "V13 integrated: current-use `ACCTTYPE` lookup join + CO docfee verification + multi-parcel recptno exclusion",
  },
  {
    id: "allegheny",
    jurisdictionName: "Allegheny County, PA Sales & Assessments",
    stateFips: "42",
    coverageScope: "Allegheny County (2012–2025 full history)",
    sourceProduct: "property_allegheny",
    deedHistoryMode: "full_history",
    armsLengthClassification: "source_coded",
    hasSqftPpsf: true,
    defaultState: "integrated_v11",
    storageEstimate: "Live in V11 snapshot",
    licenseAndPii: "CC0 Public Domain (WPRDC / Allegheny County)",
    endpointNote: "V11 integrated: full sales history (`2012–2025`) + parcel assessments",
  },
  {
    id: "ct",
    jurisdictionName: "Connecticut OPM Statewide Sales",
    stateFips: "09",
    coverageScope: "All 9 CT Planning Regions (09110–09190, 2007–2024)",
    sourceProduct: "property_ct",
    deedHistoryMode: "full_history",
    armsLengthClassification: "unclassified_roll",
    hasSqftPpsf: false,
    hasPersistentParcelId: false,
    defaultState: "integrated_v11",
    storageEstimate: "Live in V11 snapshot",
    licenseAndPii: "CT OPM Open Data; no persistent assessor parcel ID in raw CSV",
    endpointNote: "Keyed by `town|listyear|serialnumber`; lacks parcel roll (`incomplete_town_reporting` flagged)",
  },
  {
    id: "king",
    jurisdictionName: "King County, WA Assessor Sales & Parcels",
    stateFips: "53",
    coverageScope: "King County (2024–2025 rolling window)",
    sourceProduct: "property_king",
    deedHistoryMode: "rolling_window",
    armsLengthClassification: "source_coded",
    hasSqftPpsf: true,
    defaultState: "integrated_v11",
    storageEstimate: "Live in V11 snapshot",
    licenseAndPii: "King County Assessor public extract; buyer/seller names redacted",
    endpointNote: "Rolling multi-year sales window (`rolling_window_sales_file`; complete years only)",
  },
  {
    id: "ma",
    jurisdictionName: "MassGIS Massachusetts Standardized Parcels",
    stateFips: "25",
    coverageScope: "All 14 MA counties / 351 towns (latest sale yr 2025)",
    sourceProduct: "property_ma",
    deedHistoryMode: "latest_sale_per_parcel",
    armsLengthClassification: "unclassified_roll",
    hasSqftPpsf: true,
    defaultState: "integrated_v11",
    storageEstimate: "Live in V11 snapshot (tabular only)",
    licenseAndPii: "Commonwealth open data; OWNER1 redacted at ingestion",
    endpointNote: "Latest-sale-only roll (`last_sale_per_parcel`, latest complete yr `2025`)",
  },
  {
    id: "mn",
    jurisdictionName: "Twin Cities MetroGIS Regional Parcels",
    stateFips: "27",
    coverageScope: "7 Twin Cities Counties, MN (latest sale yr 2024)",
    sourceProduct: "property_mn",
    deedHistoryMode: "latest_sale_per_parcel",
    armsLengthClassification: "unclassified_roll",
    hasSqftPpsf: true,
    defaultState: "integrated_v11",
    storageEstimate: "Live in V11 snapshot",
    licenseAndPii: "CC0 Public Domain (MN Geospatial Commons)",
    endpointNote: "Latest-sale-only roll (`last_sale_per_parcel`, latest complete yr `2024`)",
  },
  {
    id: "philadelphia_pa",
    jurisdictionName: "City of Philadelphia OPA Property Assessments",
    stateFips: "42",
    coverageScope: "Philadelphia County (~583k properties)",
    sourceProduct: "philadelphia_opa",
    deedHistoryMode: "latest_sale_per_parcel",
    armsLengthClassification: "unclassified_roll",
    hasSqftPpsf: true,
    defaultState: "adapter_ready_v13",
    storageEstimate: "~120 MB selective Parquet",
    licenseAndPii: "Philadelphia CARTO CSV/SQL open data; PII excluded",
    endpointNote: "Adapter ready; awaiting backend ingestion & contract verification",
  },
];

export interface MergedJurisdictionRow {
  spec: JurisdictionAdapterSpec;
  live: PropertyStatusJurisdiction | null;
}

/** Merge static adapter specs with live /parcels/status rows, preserving unknown new backend jurisdictions automatically. */
export function mergeLiveJurisdictions(liveRows: PropertyStatusJurisdiction[] = []): MergedJurisdictionRow[] {
  const byId = new Map<string, PropertyStatusJurisdiction>();
  for (const r of liveRows) byId.set(r.group, r);

  const out: MergedJurisdictionRow[] = JURISDICTION_ADAPTERS.map((spec) => {
    const match = byId.get(spec.id) ?? (spec.stateFips ? byId.get(spec.stateFips) : undefined) ?? null;
    if (match) {
      byId.delete(match.group);
    }
    return { spec, live: match };
  });

  // Automatically surface any newly added backend jurisdictions without UI rewrites
  for (const live of byId.values()) {
    const resSales = live.usable_residential ?? live.usable ?? 0;
    const totalParcels = live.parcels ?? live.parcel_count ?? 0;
    out.push({
      spec: {
        id: live.group,
        jurisdictionName: live.name,
        stateFips: live.fips ?? "active",
        coverageScope: `${totalParcels.toLocaleString()} parcels${live.effective_date ? ` · roll ${live.effective_date}` : ""}`,
        sourceProduct: `property_${live.group}`,
        deedHistoryMode: "full_history",
        armsLengthClassification: "partial",
        hasSqftPpsf: true,
        defaultState: "integrated_v9",
        storageEstimate: "Live backend snapshot",
        licenseAndPii: "Public roll/deed source (PII redacted at ingestion)",
        endpointNote: `Live in snapshot (${resSales.toLocaleString()} usable residential sales)`,
      },
      live,
    });
  }
  return out;
}

export interface PropertyIdentifierSemantics {
  displayId: string;
  isPersistentParcel: boolean;
  label: string;
  warning: string | null;
}

/**
 * Detect synthetic sale-record identifiers (such as CT `listyear-serial` or pipe-delimited `town|year|serial`)
 * that must never be treated as persistent assessor parcel identifiers (APNs).
 */
export function isSyntheticSaleIdentifier(id: string | null | undefined, jurisdictionGroup?: string | null): boolean {
  const cleanId = (id ?? "").trim();
  const group = (jurisdictionGroup ?? "").trim().toLowerCase();
  if (!cleanId) return true;
  if (group === "ct" || group === "property_ct" || group.includes("connecticut")) return true;
  if (cleanId.includes("|") || cleanId.startsWith("synth:")) return true;
  // Town-scoped grand-list year + serial numbers (e.g. "2004-40024") collide across towns without a town prefix.
  if (/^(19|20)\d{2}-\d{3,7}$/.test(cleanId)) return true;
  return false;
}

/** Label an identifier safely so synthetic sale keys cannot pass as persistent property APNs. */
export function describePropertyIdentifier(id: string | null | undefined, jurisdictionGroup?: string | null): PropertyIdentifierSemantics {
  const cleanId = (id ?? "").trim() || "Unavailable";
  if (isSyntheticSaleIdentifier(cleanId, jurisdictionGroup)) {
    return {
      displayId: cleanId,
      isPersistentParcel: false,
      label: `Synthetic sale-record ID ${cleanId}`,
      warning:
        "Synthetic or composite sale identifier — not a persistent assessor parcel number (APN) and unsafe for cross-town or longitudinal parcel joins.",
    };
  }
  return {
    displayId: cleanId,
    isPersistentParcel: true,
    label: `Parcel ${cleanId}`,
    warning: null,
  };
}

export interface PriceSemanticRow {
  concept: string;
  representativeMetric: string;
  valuationBasis: string;
  cashInclusion: string;
  neverConflateWith: string;
}

export const PRICE_SEMANTICS_SPECTRUM: PriceSemanticRow[] = [
  {
    concept: "Recorded Deed Sale Price",
    representativeMetric: "property_median_sale_price",
    valuationBasis: "Closed arms-length / qualifying market deed consideration (>= $1,000, single-parcel)",
    cashInclusion: "Includes both cash and financed transfers",
    neverConflateWith: "Tax assessments, UAD appraisals, asking prices, ACS owner estimates",
  },
  {
    concept: "Tax Assessed Value",
    representativeMetric: "property_median_assessed_value",
    valuationBasis: "Municipal/state assessor tax roll value (statutory ratio varies by jurisdiction)",
    cashInclusion: "Parcel stock universe (`assessed_total > 0`), independent of sale financing",
    neverConflateWith: "Market sale prices or collateral appraisals",
  },
  {
    concept: "Sampled Mortgage Property Value (NMDB)",
    representativeMetric: "nmdb_avg_origination_property_value",
    valuationBasis: "5% credit-bureau sample mean of purchase price or appraisal at mortgage origination (`not_sale_price`)",
    cashInclusion: "Excludes cash buyers & non-first-lien transfers; `suppressed_by_source` preserved as null",
    neverConflateWith: "All-buyer recorded deed prices or tax assessments",
  },
  {
    concept: "UAD Appraised Value",
    representativeMetric: "uad_median_appraised_value",
    valuationBasis: "GSE Uniform Appraisal Dataset collateral valuation (`appraised_value_not_sale_price`)",
    cashInclusion: "Excludes cash purchases (`excludes_cash_purchases`)",
    neverConflateWith: "All-buyer recorded deed prices",
  },
  {
    concept: "Asking / List Price",
    representativeMetric: "rdc_median_listing_price (Gated)",
    valuationBasis: "Active seller offer price prior to negotiation or closing",
    cashInclusion: "Gated under Realtor.com D18 / MLS terms; never substitutes for settled price",
    neverConflateWith: "Recorded sale prices or closed market clearing prices",
  },
  {
    concept: "Owner Self-Estimated Value",
    representativeMetric: "acs_median_home_value",
    valuationBasis: "Census ACS survey respondent estimate with 90% MOE & cap-coding disclosure",
    cashInclusion: "Owner-occupied stock universe; subject to self-reporting & sampling variance",
    neverConflateWith: "Recorded transaction prices or assessor valuations",
  },
];

export interface FhfaProgramSpec {
  id: string;
  program: string;
  geographyScope: string;
  keySeries: string;
  vintageAndSuppression: string;
}

export const FHFA_NATIONAL_MORTGAGE_SPECS: FhfaProgramSpec[] = [
  {
    id: "fhfa_nmdb",
    program: "FHFA National Mortgage Database (NMDB) — Live in V10",
    geographyScope: "Nation, 4 Regions, 9 Census Divisions, 51 States/DC, 67 Metros & 33 Metro Divisions",
    keySeries: "Quarterly stock (2013+, rate buckets <3% to 6%+, MTM LTV, score), delinquency performance (2002+), & annual originations (1998+)",
    vintageAndSuppression: "5% sample (`nmdb_5pct_sample`); suppressed/unpublished cells remain null (`suppressed_by_source` / `not_published`), never zero.",
  },
  {
    id: "fhfa_loan_limits",
    program: "FHFA Conforming Loan Limits (CLL) — Live in V10",
    geographyScope: "All U.S. Counties & County-Equivalents (3,220–3,222 counties incl. PR; 2022–2027)",
    keySeries: "1–4 unit statutory county limits (`fhfa_conforming_loan_limit`, `_2unit`, `_3unit`, `_4unit`), incl. Nov-announced 2027 caps",
    vintageAndSuppression: "Annual calendar acquisition caps (`available_from` tracks November/April announcement schedule).",
  },
  {
    id: "fhfa_hpi_archive",
    program: "FHFA Historical Archive & Wayback Vintages (Deferred)",
    geographyScope: "Nation, States, CBSAs, Counties, ZIP3, Census Tracts",
    keySeries: "Pre-2026-03 historical HPI releases separated cleanly from `revised_vintage_values` master series",
    vintageAndSuppression: "HTTP `Last-Modified` (`origin_last_modified_header`) kept distinct from Wayback crawl timestamps (`archive_crawl_unverified_pub_date`, `available_from = null`).",
  },
];
