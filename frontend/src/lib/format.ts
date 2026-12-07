// Display rules. null is "Unavailable" with its reason; 0 is a real zero and is shown as 0.

export const UNAVAILABLE = "Unavailable";

const MISSING_REASONS: Record<string, string> = {
  not_published: "Not published by the source for this geography and period",
  unaggregatable: "Cannot be aggregated to this geography from published data",
  incomplete_members: "Some member counties are missing, so the total is not computed",
  not_computable: "Inputs are missing, so it cannot be computed",
  suppressed_by_source: "Suppressed by the source (disclosure or reliability)",
  zero_denominator: "Denominator is zero, so the rate is undefined",
};

export function missingReasonText(reason: string | null | undefined): string {
  if (!reason) return "No value in this release";
  return MISSING_REASONS[reason] ?? reason.replaceAll("_", " ");
}

const count = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const dec1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const dec2 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });

/** Format a value with its unit. Returns "Unavailable" only for null/undefined/NaN. */
export function formatValue(value: number | null | undefined, unit: string | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return UNAVAILABLE;
  switch (unit) {
    case "percent":
      return `${dec1.format(value)}%`;
    case "percentage points":
      return `${value > 0 ? "+" : ""}${dec1.format(value)} pp`;
    case "USD":
    case "usd_nominal":
      return usd.format(value);
    case "thousand USD":
      return usd.format(value * 1000);
    case "ratio":
      return dec2.format(value);
    case "index":
      return dec1.format(value);
    case "proportion":
      return `${dec1.format(value * 100)}%`;
    default:
      return count.format(value);
  }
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
  return `${pct > 0 ? "+" : ""}${dec1.format(pct)}%`;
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
  bps: "Census BPS",
  qcew: "BLS QCEW",
  pmms: "Freddie Mac PMMS",
  realtor: "Realtor.com",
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
  geography: "Census geography / OMB delineations",
  bls_laus: "BLS Local Area Unemployment Statistics",
  building_permits: "Census Building Permits Survey (BPS)",
  bls_qcew: "BLS QCEW Covered Employment",
  freddie_pmms: "Freddie Mac PMMS",
  realtor_inventory: "Realtor.com Inventory (Gated)",
};

export function sourceName(s: string): string {
  return SOURCES[s] ?? s;
}

export const GEO_TYPE_LABEL: Record<string, string> = {
  nation: "Nation",
  state: "State",
  county: "County",
  metro: "Metro area",
  school_district_unified: "Unified school district",
  school_district_elementary: "Elementary school district",
  school_district_secondary: "Secondary school district",
};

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
  derived_from_metropolitan_divisions: "Derived from FHFA's metropolitan division indexes (FHFA publishes none for this metro)",
  small_population: "Small population (<10,000): rates may be noisy",
  current_rate_on_latest_acs_values: "Latest PMMS mortgage rate applied to latest ACS values",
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
