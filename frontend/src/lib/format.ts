// Display rules. null is "Unavailable" with its reason; 0 is a real zero and is shown as 0.

export const UNAVAILABLE = "Unavailable";

const MISSING_REASONS: Record<string, string> = {
  not_published: "Not published by the source for this geography and period",
  unaggregatable: "Cannot be aggregated to this geography from published data",
  incomplete_members: "Some member counties are missing, so the total is not computed",
  not_computable: "Inputs are missing, so it cannot be computed",
  suppressed_by_source: "Suppressed by the source (disclosure or reliability)",
  zero_denominator: "Denominator is zero, so the rate is undefined",
  below_display_threshold: "Withheld below minimum sample threshold (< 30 qualifying sales)",
  not_covered_jurisdiction: "Outside the public property-record jurisdictions integrated so far (see Recorded transactions)",
  outside_as_of_cutoff: "Excluded under active point-in-time as_of date cutoff",
};

export function missingReasonText(reason: string | null | undefined): string {
  if (!reason) return "No value in this release";
  return MISSING_REASONS[reason] ?? reason.replaceAll("_", " ");
}

const count = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const dec1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const dec2 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

const isZeroText = (s: string) => !/[1-9]/.test(s);
/** Format with a number formatter, never showing "-0.0": a value that rounds to zero is shown unsigned. Precision is unchanged. */
export function fmt(nf: Intl.NumberFormat, v: number): string {
  const s = nf.format(v);
  return s.startsWith("-") && isZeroText(s) ? s.slice(1) : s;
}
/** Signed display ("+1.2", "-1.2", "0.0"): no sign when the displayed magnitude is zero. */
export function signed(nf: Intl.NumberFormat, v: number): string {
  const s = fmt(nf, v);
  return v > 0 && !isZeroText(s) ? `+${s}` : s;
}

/** Format a value with its unit. Returns "Unavailable" only for null/undefined/NaN. */
export function formatValue(value: number | null | undefined, unit: string | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return UNAVAILABLE;
  switch (unit) {
    case "percent":
      return `${fmt(dec1, value)}%`;
    case "percentage points":
      return `${signed(dec1, value)} pp`;
    case "USD":
    case "usd_nominal":
      return fmt(usd, value);
    case "USD per month":
      return `${fmt(usd, value)}/mo`;
    case "year":
      return String(Math.round(value));
    case "years":
      return `${fmt(dec1, value)} yrs`;
    case "thousand":
      return fmt(count, value * 1000);
    case "months":
      return `${fmt(dec1, value)} mo`;
    case "USD per sqft":
      return `${fmt(usd, value)}/sq ft`;
    case "thousand USD":
      return fmt(usd, value * 1000);
    case "million USD":
      return `$${fmt(count, value)}M`;
    case "billion USD":
      return `$${fmt(dec1, value)}B`;
    case "score":
    case "jobs":
      return fmt(count, value);
    case "score_0_100":
      return `${fmt(dec1, value)} / 100`;
    case "USD_per_year":
      return `${fmt(usd, value)}/yr`;
    case "ratio":
    case "persons per household":
      return fmt(dec2, value);
    case "index":
      return fmt(dec1, value);
    case "proportion":
      return `${fmt(dec1, value * 100)}%`;
    default:
      return fmt(count, value);
  }
}

/** A signed change in a value's own unit ("+1.2%", "-$3,000", "0.0%"); never "-0.0" or "+0.0". */
export function formatChange(v: number | null | undefined, unit: string | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return UNAVAILABLE;
  if (unit === "percentage points") return formatValue(v, unit);
  const s = formatValue(v, unit);
  return v > 0 && /[1-9]/.test(s) ? `+${s}` : s;
}

/** A signed percent already in percent units, at fixed precision ("+2.31%"). */
export function formatSignedPercent(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  const nf = new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${signed(nf, v)}%`;
}

/** Margin of error at 90%, in the value's unit, or null when there is none. */
export function formatMoe(moe: number | null | undefined, unit: string | null | undefined): string | null {
  if (moe === null || moe === undefined || Number.isNaN(moe)) return null;
  const s = formatValue(Math.abs(moe), unit === "percentage points" ? "percent" : unit);
  return `±${unit === "percentage points" ? s.replace("%", " pp") : s}`;
}

/** Signed growth given as a proportion (forecasts) or as percent. */
export function formatGrowth(v: number | null | undefined, asProportion = true): string {
  if (v === null || v === undefined || Number.isNaN(v)) return UNAVAILABLE;
  const pct = asProportion ? v * 100 : v;
  return `${signed(dec1, pct)}%`;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "Unknown";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" });
}

const PRODUCTS: Record<string, string> = {
  acs1: "ACS 1-year",
  acs5: "ACS 5-year",
  pep: "Population Estimates",
  irs_soi: "IRS SOI migration",
  hmda_lar: "HMDA",
  fhfa_hpi: "FHFA HPI",
  bls_laus: "BLS LAUS",
  fhfa_hpi_county: "FHFA county HPI (annual)",
  fhfa_hpi_zip5: "FHFA ZIP5 HPI (annual)",
  fhfa_hpi_zip3: "FHFA ZIP3 HPI (quarterly)",
  fhfa_hpi_tract: "FHFA tract HPI (annual)",
  fhfa_uad: "FHFA UAD appraisals",
  bps: "Census BPS",
  bps_place: "Census BPS (permit office)",
  qcew: "BLS QCEW",
  pmms: "Freddie Mac PMMS",
  realtor: "Realtor.com",
  hud_fmr: "HUD Fair Market Rent",
  hud_safmr: "HUD Small Area FMR",
  hud_usps: "HUD-USPS Crosswalk",
  alfred: "ALFRED Vintages",
  nces_ccd: "NCES CCD",
  property_records: "Public Property & Recorded Sales",
  census_new_residential_sales: "Census New Residential Sales",
  census_new_residential_construction: "Census New Residential Construction",
  census_hvs: "Census HVS",
  nmdb_outstanding: "FHFA NMDB Outstanding Mortgages",
  nmdb_new: "FHFA NMDB New Originations",
  nmdb_performance: "FHFA NMDB Mortgage Performance",
  fhfa_hpi_archive: "FHFA Historical Archive Vintages",
  fhfa_loan_limits: "FHFA Conforming Loan Limits",
  loan_limits: "FHFA Conforming Loan Limits",
  lodes_wac: "Census LEHD LODES8 Workplace Jobs",
  lodes_od: "Census LEHD LODES8 Commuting Flows",
  fema_nri_counties: "FEMA National Risk Index (County Dec 2025)",
  cfpb_mortgage_performance_trends: "CFPB Mortgage Performance Trends",
  hud_fmr_statedata: "HUD Fair Market Rents (API)",
  hud_il_statedata: "HUD Income Limits (API)",
  fred: "St. Louis Fed FRED API",
  property_dc: "D.C. OTR Property Sales & CAMA",
  property_fl: "Florida DOR SDF Sales & Rolls",
  property_md: "Maryland SDAT Parcel Rolls",
  property_nj: "New Jersey MOD-IV Tax Lists",
  property_nyc: "NYC DOF Sales & DCP PLUTO",
  property_cook: "Cook County, IL Assessor Sales & Parcels",
  property_il: "Illinois DOR PTAX-203 Declarations (excl. Cook)",
  property_allegheny: "Allegheny County, PA Sales & Assessments",
  property_ct: "Connecticut OPM Sales (Planning Regions)",
  property_king: "King County, WA Sales & Parcels",
  property_ma: "MassGIS Massachusetts Standardized Parcels",
  property_mn: "Twin Cities MetroGIS Parcels (MN)",
};

export function productName(p: string): string {
  return PRODUCTS[p] ?? p;
}

const SOURCES: Record<string, string> = {
  acs: "Census ACS",
  population_estimates: "Census Population Estimates",
  irs_soi_migration: "IRS SOI migration",
  hmda: "HMDA (FFIEC/CFPB)",
  fhfa_hpi: "FHFA House Price Index",
  fhfa_uad: "FHFA Uniform Appraisal Dataset (UAD)",
  geography: "Census geography / OMB delineations",
  bls_laus: "BLS Local Area Unemployment Statistics",
  building_permits: "Census Building Permits Survey (BPS)",
  bls_qcew: "BLS QCEW Covered Employment",
  freddie_pmms: "Freddie Mac PMMS",
  realtor_inventory: "Realtor.com Inventory (Gated)",
  hud_fmr: "HUD Fair Market Rents",
  hud_usps_crosswalk: "HUD-USPS ZIP Crosswalk",
  alfred_fhfa: "ALFRED FHFA Historical Vintages",
  school_districts: "NCES EDGE & CCD School Districts",
  redfin_datacenter: "Redfin Data Center (Non-Commercial)",
  zillow_research: "Zillow Research (Bridge Required)",
  regrid_parcels: "Regrid Parcel Data (Licensed)",
  attom_property: "ATTOM Property & Deeds (Licensed)",
  ml_residential: "ML / Commercial",
  mls_reso: "RESO Web API MLS Feeds (Licensed)",
  property_records: "Public Recorder / Assessor Rolls (12 Groups)",
  census_new_residential_sales: "Census / HUD Survey of Construction (New Sales)",
  census_new_residential_construction: "Census New Residential Construction",
  census_hvs: "Census Housing Vacancies & Homeownership (CPS/HVS)",
  fhfa_nmdb: "FHFA National Mortgage Database (NMDB)",
  fhfa_loan_limits: "FHFA Conforming Loan Limits (CLL)",
  lehd_lodes: "Census LEHD LODES8 Workplace & Commuting",
  fema_nri: "FEMA National Risk Index (Planning Index)",
  cfpb_mpt: "CFPB Mortgage Performance Trends (NMDB Sample)",
  hud_fmr_il: "HUD Fair Market Rents & Income Limits (API)",
  fred: "Federal Reserve Bank of St. Louis (FRED API)",
  fhfa_hpi_archive: "FHFA HPI Historical Archive Vintages",
  wayback_fhfa: "Internet Archive FHFA Vintages (Unverified Dates)",
  cook_county_sales: "Cook County, IL Assessor Parcel Sales (Adapter Ready)",
  allegheny_county_sales: "Allegheny County, PA Property Sales & Assessments (Adapter Ready)",
  massgis_parcels: "MassGIS Massachusetts Standardized Parcels (Adapter Ready)",
  philadelphia_opa: "City of Philadelphia OPA Property Assessments (Adapter Ready)",
  king_county_sales: "King County, WA Assessor Sales & Parcels (Adapter Ready)",
  metrogis_parcels: "Twin Cities MetroGIS Regional Parcels (Adapter Ready)",
};

export function sourceName(s: string): string {
  return SOURCES[s] ?? s;
}

export const GEO_TYPE_LABEL: Record<string, string> = {
  nation: "Nation",
  region: "Census region",
  census_division: "Census division",
  state: "State",
  county: "County",
  metro: "Metro area",
  metro_division: "Metropolitan division",
  micro: "Micropolitan area",
  county_subdivision: "Town / township (county subdivision)",
  place: "City / place",
  zcta: "ZCTA (approximates ZIP code)",
  zip: "ZIP code (USPS, FHFA index only)",
  zip3: "3-digit ZIP (FHFA)",
  tract: "Census tract",
  block_group: "Block group",
  permit_office: "Permit-issuing jurisdiction (BPS)",
  school_district_unified: "Unified school district",
  school_district_elementary: "Elementary school district",
  school_district_secondary: "Secondary school district",
  attendance_zone: "School attendance zone",
  parcel: "Parcel",
};

/** Format a value, displaying Census top-coded / bottom-coded intervals as cap labels (e.g. "$3,500+"). */
export function formatObservationValue(
  value: number | null | undefined,
  unit: string | null | undefined,
  flags?: string[] | null,
  metricCode?: string | null,
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return UNAVAILABLE;
  const f = flags ?? [];
  const isTop = f.includes("top_coded");
  const isBottom = f.includes("bottom_coded");
  if (isTop) {
    if (metricCode === "acs_median_gross_rent" || value === 3501) return "$3,500+";
    if (metricCode === "acs_median_real_estate_taxes" || value === 10001) return "$10,000+";
    if (metricCode === "acs_median_household_income" || value === 250001) return "$250,000+";
    if (unit === "USD" || unit === "usd_nominal") {
      const cap = value % 10 === 1 ? value - 1 : value;
      return `${formatValue(cap, unit)}+`;
    }
    return `${formatValue(value, unit)}+`;
  }
  if (isBottom) {
    if (metricCode === "acs_median_gross_rent" || value === 99) return "<$100";
    if (metricCode === "acs_median_real_estate_taxes" || value === 199) return "<$200";
    if (metricCode === "acs_median_household_income" || value === 2499) return "<$2,500";
    if (unit === "USD" || unit === "usd_nominal") {
      const floor = value % 10 === 9 ? value + 1 : value;
      return `<${formatValue(floor, unit)}`;
    }
    return `<${formatValue(value, unit)}`;
  }
  return formatValue(value, unit);
}

export function isCensoredFlags(flags?: string[] | null): boolean {
  if (!flags) return false;
  return flags.includes("top_coded") || flags.includes("bottom_coded") || flags.includes("unrecognized_censoring_code");
}

const FLAG_TEXT: Record<string, string> = {
  moe_approximate: "MOE approximated from components",
  moe_unavailable: "No margin of error available",
  top_coded: "Top-coded by the source",
  bottom_coded: "Bottom-coded by the source",
  unrecognized_censoring_code: "Open-ended value in an unrecognized source code",
  prototype_summary_file: "Prototype release",
  revised_each_release: "Revised in every release",
  revised_vintage_values: "History is the latest revision, not as first published",
  nominal_dollars: "Nominal dollars (not inflation-adjusted)",
  derived_from_members: "Summed from member counties",
  excludes_cash_purchases: "Excludes cash purchases",
  filer_universe: "Tax filers only",
  labels_unverified: "Source labels not verified",
  ratio_of_medians_different_universes: "Ratio of medians from different universes",
  not_a_shortage_measure: "Not a measure of housing shortage",
  threshold_change: "Reporting threshold changed",
  partial_period: "Partial period",
  interval_midpoints: "Computed from interval midpoints",
  intra_metro_pairs_unresolved: "Moves within the metro cannot be separated",
  intra_metro_flows_cancel: "Moves within the metro cancel out",
  cumulative_window_change: "Change between 5-year windows",
  not_seasonally_adjusted: "Not seasonally adjusted",
  preliminary: "Preliminary; BLS revises it",
  bls_metro_delineation: "BLS metro definition",
  available_from_retrieval: "Available-from date is our retrieval date",
  available_from_source_stated: "Available-from date as stated by the source",
  developmental_index: "Developmental index (FHFA)",
  index_not_price: "House price index — not a median sale price",
  substituted_area_index: "Substituted metro/state index for this 3-digit ZIP",
  appraised_value_not_sale_price: "Appraised value (UAD) — not a recorded sale price",
  permits_not_completions: "Building permits authorized — not housing completions or starts",
  includes_imputation: "Includes Census imputation for non-reporting offices",
  last_sale_per_parcel: "Roll holds last sale per parcel only (latest complete year published)",
  roll_year_sales_file: "Roll-year sales file (month precision; latest complete year published)",
  latest_covered_year: "Latest complete covered year in this roll",
  below_display_threshold: "Suppressed (< 30 qualifying sales)",
  parcel_count_current_roll: "Turnover denominator is the current parcel roll",
  records_not_redistributed: "Individual deed/parcel records stay local (statistics only)",
  new_construction_only: "New construction only — not existing home sales or MLS",
  derived_from_metropolitan_divisions: "Derived from FHFA's metropolitan division indexes (FHFA publishes none for this metro)",
  small_population: "Small population (<10,000): rates may be noisy",
  current_rate_on_latest_acs_values: "Latest PMMS mortgage rate applied to latest ACS values",
  origin_last_modified_header: "Publication date reflects origin HTTP Last-Modified header",
  archive_crawl_unverified_pub_date: "Wayback archive capture timestamp only — publication date unverified for strict as_of",
  suppressed_by_source: "Suppressed by source for disclosure/sample protection",
  last_sale_only_no_full_deed_history: "Roll holds latest sale per parcel only (no multi-year deed history)",
  nmdb_5pct_sample: "5% credit-bureau sample of closed-end first-lien mortgages (not a census)",
  sample_estimate: "Sampled survey/credit-bureau estimate (subject to sampling variance)",
  not_sale_price: "Purchase price or appraisal of mortgaged homes only — not all-buyer recorded sale price",
  loan_count_weighted: "Loan-count weighted mean (NMDB VALUE1)",
  workplace_based: "Workplace location (jobs located here — not resident labor force)",
  lodes8_all_jobs: "LEHD LODES8 All Jobs (private + public WAC benchmark)",
  calendar_year_of_acquisition: "Statutory limit applies to mortgages acquired in calendar year",
  planning_index_not_local_assessment: "National relative planning index — never a parcel engineering assessment or insurance quote",
  od_excludes_ak_mi: "LODES OD 2024 excludes Alaska & Michigan (no 2024 OD files published)",
  commuting_flows: "LODES8 workplace-to-residence commuting flow counts",
  incomplete_town_reporting: "Some Connecticut towns omitted in this year; CT OPM lacks assessor parcel IDs",
  rolling_window_sales_file: "Rolling multi-year sales window (only complete covered years published)",
  county_filing_onset: "County starts at its property-transfer e-filing onset",
  first_available_capped: "Estimated first-release date capped at verified held-file availability",
  first_published_calendar: "First-available date set from verified publisher release calendar",
  first_publication: "Uses publisher first-publication clock for research timing (subject to later revisions)",
  co_adams_current_use: "Residential class uses current Adams County Property Values lookup (historical use may differ)",
};

/** Human text for a quality flag; cv:* is shown as reliability elsewhere, vintage_* and counters are dropped. */
export function flagText(flag: string): string | null {
  const [key, arg] = flag.split(":");
  if (key === "cv" || key.startsWith("vintage_") || key === "delineation_2023_applied" || key === "filing_year_pair") return null;
  if (key === "valid_n" || key === "eligible_n") return null;
  if (key === "age_not_reported") return `Age not reported: ${arg}`;
  if (key === "null_members" || key === "missing_members") return `${arg} member geographies without a value`;
  if (key === "excluded_unknown_filters") return `${arg} records excluded (unknown filters)`;
  if (key === "division_weights") return `Divisions weighted by owner-occupied units, ACS ${arg?.replace("acs5_", "5-year ") ?? ""}`;
  return FLAG_TEXT[key] ?? key.replaceAll("_", " ");
}

/** Reliability grade from cv:* quality flags, falling back to 90% MOE-derived CV when flags omit it. */
export function reliabilityOf(
  flags: string[] | null | undefined,
  value?: number | null,
  moe?: number | null,
): string | null {
  const f = flags?.find((x) => x.startsWith("cv:"));
  if (f) return f.slice(3);
  if (value !== null && value !== undefined && moe !== null && moe !== undefined && Number.isFinite(value) && Number.isFinite(moe) && value !== 0) {
    const cv = (Math.abs(moe) / 1.645 / Math.abs(value)) * 100;
    if (cv <= 15) return "reliable";
    if (cv <= 30) return "use_caution";
    return "unreliable";
  }
  return null;
}

export const FREQUENCY_OPTIONS_BY_METRIC: Record<string, { value: string; label: string }[]> = {
  fhfa_hpi_po_sa: [
    { value: "quarterly", label: "Quarterly (SA)" },
    { value: "monthly", label: "Monthly (Nation SA)" },
  ],
  fhfa_hpi_at_nsa: [{ value: "quarterly", label: "Quarterly (NSA)" }],
  bps_units_total: [
    { value: "", label: "Annual total" },
    { value: "monthly", label: "Monthly (first-published)" },
  ],
  bps_units_single_family: [
    { value: "", label: "Annual total" },
    { value: "monthly", label: "Monthly (first-published)" },
  ],
  bps_units_multifamily_5plus: [
    { value: "", label: "Annual total" },
    { value: "monthly", label: "Monthly (first-published)" },
  ],
  qcew_employment: [
    { value: "", label: "Annual average" },
    { value: "quarterly", label: "Quarterly (NSA)" },
  ],
  uad_appraisal_count: [
    { value: "purchase", label: "Purchase appraisals" },
    { value: "all_purposes", label: "All purposes" },
  ],
  uad_median_appraised_value: [
    { value: "purchase", label: "Purchase appraisals" },
    { value: "all_purposes", label: "All purposes" },
  ],
  uad_p25_appraised_value: [
    { value: "purchase", label: "Purchase appraisals" },
    { value: "all_purposes", label: "All purposes" },
  ],
  uad_p75_appraised_value: [
    { value: "purchase", label: "Purchase appraisals" },
    { value: "all_purposes", label: "All purposes" },
  ],
  uad_contract_to_appraised_ratio: [{ value: "purchase", label: "Purchase appraisals" }],
  uad_appraised_below_contract_share: [{ value: "purchase", label: "Purchase appraisals" }],
  nmdb_originations: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_origination_volume: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_avg_origination_amount: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_avg_origination_property_value: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_avg_origination_ltv: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_avg_origination_dti: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_avg_origination_credit_score: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_avg_origination_rate: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_avg_origination_payment: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_avg_borrower_age: [{ value: "all", label: "All mortgages" }, { value: "purchase", label: "Purchase" }, { value: "refinance", label: "Refinance" }],
  nmdb_first_time_buyer_share: [{ value: "purchase", label: "Purchase" }],
  nmdb_refinance_share: [{ value: "all", label: "All mortgages" }],
  lodes_jobs_by_earnings: [
    { value: "earnings_le_1250", label: "<= $1,250/mo" },
    { value: "earnings_1251_3333", label: "$1,251–$3,333/mo" },
    { value: "earnings_gt_3333", label: "> $3,333/mo" },
  ],
};

export function defaultCategoryForMetric(metric: string, requested?: string | null): string {
  const opts = FREQUENCY_OPTIONS_BY_METRIC[metric];
  if (!opts?.length) return "";
  if (requested !== null && requested !== undefined && opts.some((o) => o.value === requested)) return requested;
  return opts[0].value;
}

export const RELIABILITY_TEXT: Record<string, string> = {
  reliable: "Reliable (CV ≤ 15%)",
  use_caution: "Use with caution (CV 15–30%)",
  unreliable: "Unreliable (CV > 30%)",
};
