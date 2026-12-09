// Response contracts of /api/v1 (backend/app/schemas/api.py and backend/app/api/*.py).
// Dates arrive as ISO strings. A null value is "unavailable" and always carries a reason; it is never zero.

export type GeoType =
  | "nation"
  | "region"
  | "census_division"
  | "state"
  | "county"
  | "metro"
  | "metro_division"
  | "school_district_unified"
  | "school_district_elementary"
  | "school_district_secondary";

export type SmallAreaGeoType =
  | "micro"
  | "county_subdivision"
  | "place"
  | "zcta"
  | "zip"
  | "zip3"
  | "tract"
  | "block_group"
  | "permit_office";

export type ExtendedGeoType =
  | GeoType
  | SmallAreaGeoType
  | "attendance_zone"
  | "parcel";

export type MapGeoType =
  | "state"
  | "county"
  | "metro"
  | "micro"
  | "county_subdivision"
  | "place"
  | "zcta"
  | "zip"
  | "zip3"
  | "tract"
  | "block_group"
  | "permit_office"
  | "parcel";

export interface Page {
  limit: number;
  offset: number;
  total: number;
}

export interface ExcludedUndatedRelease {
  source_id: string;
  release_id: string;
  availability_basis: string;
  observations: number;
}

export interface Envelope<T> {
  snapshot_id: string;
  available_as_of: string | null;
  attribution: string[];
  data: T;
  page: Page | null;
  notes: string[];
  excluded_undated_releases?: ExcludedUndatedRelease[] | null;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details: unknown };
}

export interface Health {
  status: string;
  data_status: "ready" | "no_snapshot" | "not_built" | "invalid";
  current_snapshot: string | null;
  built: boolean;
  detail: string | null;
  checked_at: string;
  snapshot_built_at?: string | null;
  latest_release_available?: string | null;
  latest_retrieved_at?: string | null;
  releases?: number | null;
}

export interface GeographyHit {
  geo_type: GeoType;
  geo_id: string;
  geo_vintage: string;
  name: string | null;
}

export interface GeographyDetail {
  geo_type: GeoType;
  geo_id: string;
  vintages: { geo_vintage: string; name: string | null }[];
  members?: { county: string; central_outlying: string; geo_vintage: string }[];
  metros?: { cbsa: string; cbsa_title: string; geo_vintage: string }[];
  series_breaks?: Record<string, string | null>[];
  metrics: { metric_code: string; product: string; observations: number; first_period: string; last_period: string }[];
}

export interface Observation {
  geo_type: GeoType;
  geo_id: string;
  geo_vintage: string;
  geo_name: string | null;
  metric_code: string;
  category: string;
  period_label: string;
  period_start: string;
  period_end: string;
  value: number | null;
  moe: number | null;
  unit: string;
  observation_type: string;
  missing_reason: string | null;
  quality_flags: string[];
  source_id: string;
  release_id: string;
  product: string;
  published_at: string | null;
  available_from: string | null;
  first_available_from: string | null;
  availability_basis?: string;
}

export type Profile = Record<string, Observation[]>;

export interface MetricDef {
  metric_code: string;
  name: string;
  source: string | null;
  unit: string | null;
  universe: string | null;
  aggregation: string | null;
  observation_type: string | null;
  priority: string | null;
  caveat: string | null;
  label: string | null;
  status: string;
  observations: number;
  geographies?: string[] | null;
  frequencies?: string[] | null;
  evidence_class?: EvidenceClass;
  evidence_label?: string;
  evidence_note?: string | null;
  proxy_for?: string | null;
  not_a_measure_of?: string | null;
}

export type EvidenceClass = "observed" | "proxy" | "derived" | "model_estimate" | "forecast" | "scenario";

export interface SeriesPoint {
  period_label: string;
  period_start: string;
  period_end: string;
  value: number | null;
  moe: number | null;
  missing_reason: string | null;
  quality_flags: string[];
  release_id: string;
  available_from: string | null;
  observation_type: string;
  availability_basis?: string;
}

export interface SeriesSegment {
  product: string;
  geo_vintage: string;
  unit: string;
  rule: "latest_release_only" | "one_release_per_period";
  points: SeriesPoint[];
}

export interface Series {
  metric: string;
  geo_type: GeoType;
  geo_id: string;
  category: string;
  segments: SeriesSegment[];
}

export interface MapValue {
  geo_id: string;
  geo_vintage: string;
  period_label: string;
  value: number | null;
  moe: number | null;
  unit: string;
  missing_reason: string | null;
  cv: number | null;
  reliability: Reliability | null;
}

export type Reliability = "reliable" | "use_caution" | "unreliable";

export interface MapData {
  metric: string;
  geo_type: MapGeoType;
  release_id: string;
  product: string;
  period_end: string;
  period_label: string | null;
  unit: string | null;
  breaks: number[];
  published: number;
  null_values: number;
  values: MapValue[];
}

export interface Comparison {
  release_id: string;
  product: string;
  values: Observation[];
  /** overlap: the two areas share territory (true), are disjoint (false) or nesting is unknown (null). */
  differences: { a: string; b: string; difference: number | null; overlap?: boolean | null; significant_90: boolean | null }[];
}

export interface RankingRow {
  geo_id: string;
  geo_vintage: string;
  name: string | null;
  period_label: string;
  value: number;
  moe: number | null;
  unit: string;
  quality_flags: string[];
  cv: number | null;
  reliability: Reliability | null;
  rank: number;
  percentile: number;
}

export interface Rankings {
  metric: string;
  geo_type: GeoType;
  state: string | null;
  release_id: string;
  period_end: string;
  excluded_unreliable: number;
  rows: RankingRow[];
}

export interface CoverageRelease {
  release_id: string;
  product: string;
  geographies: number;
  available: number;
  null_values: number;
  missing_reasons: string[] | null;
}

export interface Coverage {
  metric: string;
  geo_type: GeoType;
  known_geographies: number;
  releases: CoverageRelease[];
}

export interface Migration {
  irs_filer_migration: Observation[];
  pep_components_latest_vintage: Observation[];
  acs_mobility: Observation[];
}

export interface SignalPoint {
  period_label: string;
  period_end: string;
  value: number | null;
  moe: number | null;
  release_id: string;
  product: string;
  available_from: string | null;
  quality_flags: string[];
}

export interface TrendSignal {
  signal: string;
  metric_code: string;
  latest: SignalPoint | null;
  previous: SignalPoint | null;
  change: number | null;
  percentile: number | null;
  peers: number | null;
  peer_group: string;
  percentile_withheld?: string;
  method?: string;
  flags?: string[];
}

export interface AcsChange {
  signal: string;
  metric_code: string;
  product: string;
  latest: SignalPoint | null;
  previous: SignalPoint | null;
  change: number | null;
  percent_change: number | null;
  significant_90: boolean | null;
  direction: "up" | "down" | "unchanged" | "no_significant_change" | "unknown";
  flags: string[];
  method: string;
}

export interface Signals {
  trends: TrendSignal[];
  international_migration: Record<string, unknown> | null;
  home_price_momentum: {
    signal: string;
    metric_code: string;
    period_end: string;
    compared_with: string;
    four_quarter_change: number | null;
    percentile: number | null;
    peers: number | null;
    peer_group: string;
    flags: string[];
  } | null;
  acs_changes: AcsChange[];
}

export interface ForecastTarget {
  target: string;
  metric_code: string;
  horizon: number;
  horizon_unit: "month" | "quarter" | "year";
  model: string;
  validation_status: string;
  status_meaning: string | null;
  evaluation_id: string;
  geographies: number;
  origin_period: string;
  max_months_ahead: number;
  flags: string;
  test_cases: number | null;
  test_origins: number | null;
  test_mae: number | null;
  test_rmse: number | null;
  test_mase: number | null;
  test_skill_vs_naive: number | null;
  test_interval_coverage: number | null;
  /** Standard error of the test coverage, clustered by forecast origin; null before forecast version 5. */
  test_interval_coverage_se?: number | null;
  /** One-sided Diebold-Mariano p-value against the naive baseline; null for the baseline itself and for snapshots forecast before version 3. */
  test_dm_pvalue_vs_naive?: number | null;
}

export interface ForecastRecord extends ForecastTarget {
  geo_type: GeoType;
  geo_id: string;
  geo_vintage: string;
  origin_date: string;
  target_period: string;
  months_ahead: number;
  role: "published" | "baseline";
  point: number | null;
  lower: number | null;
  upper: number | null;
  interval_level: number;
  unit: string;
  origin_level: number | null;
  point_level: number | null;
  lower_level: number | null;
  upper_level: number | null;
  training_snapshot: string;
  forecast_version: string;
}

export interface SnapshotSummary {
  snapshot_id: string;
  current: boolean;
  releases: number;
  sources: string[];
  built: boolean;
}

export interface Release {
  source_id: string;
  release_id: string;
  source_url: string;
  sha256: string;
  retrieved_at: string;
  published_at: string | null;
  availability_status: string;
  schema_version: string;
  terms_url?: string | null;
  available_from: string | null;
}

export interface ScenarioSeedValue {
  metric_code: string;
  value: number;
  moe: number | null;
  release_id: string;
  product: string;
  period_label: string;
  available_from: string | null;
}

export interface MortgageScenario {
  observation_type: "scenario_arithmetic";
  inputs: {
    price: number;
    income: number | null;
    down_payment_pct: number;
    rate_pct: number;
    term_years: number;
    tax_rate_pct: number | null;
    insurance_annual: number | null;
    hoa_monthly: number | null;
    price_source: string;
    income_source: string | null;
  };
  loan_amount: number;
  monthly: { principal_interest: number; property_tax: number | null; insurance: number | null; hoa: number | null; total: number };
  burden_pct: number | null;
  burden_threshold_pct: number;
  cost_burdened: boolean | null;
  price_at_threshold: number | null;
  excluded_costs: string[];
  sensitivity: { rates_pct: number[]; price_scales: number[]; burden_pct: (number | null)[][] } | null;
  input_range: { low: number | null; high: number | null } | null;
  seed: { price: ScenarioSeedValue; income: ScenarioSeedValue; geo_vintage: string } | null;
}

export interface SegmentSummary {
  segment: number;
  members: number;
  fitted_members: number;
  description: string;
  centroid_z: Record<string, number>;
  medians: Record<string, number>;
  /** Over the members the groups were fitted on; absent in runs before segments version 3. */
  fitted_medians?: Record<string, number>;
}

export interface Segments {
  geo_type: "county" | "metro";
  release_id: string;
  available_from: string | null;
  features: string[];
  k: number;
  stable: boolean;
  structure: "strong" | "reasonable" | "weak" | "no_substantial_structure";
  structure_text: string;
  candidates: { k: number; silhouette: number; davies_bouldin: number; stability_mean_ari: number; stability_p10_ari: number }[];
  n_fit: number;
  n_assigned_low_reliability: number;
  n_without_segment: number;
  segments: SegmentSummary[];
}

export interface GeoSegment {
  geo_type: "county" | "metro";
  geo_id: string;
  name: string | null;
  release_id: string;
  segment: number;
  fitted: boolean;
  distance: number;
  margin: number;
  profile: Record<string, number>;
  segment_summary: SegmentSummary;
  peers: { geo_id: string; geo_vintage: string; name: string | null; segment: number; fitted: boolean; distance: number; robustness?: number | null }[];
  /** Null for segment runs made before standard errors were stored. */
  peer_robustness?: { draws: number; mean: number; pool: number; method: string } | null;
}

export type IndexName =
  | "buyer_demand"
  | "seller_pressure"
  | "market_liquidity"
  | "migration_momentum"
  | "affordability"
  | "supply_demand_imbalance"
  | "market_risk"
  | "opportunity";

export interface IndexComponentDef {
  component: string;
  label: string;
  definition: string;
  direction: 1 | -1;
}

export interface IndexPartDef {
  index: IndexName;
  direction: 1 | -1;
}

export interface IndexValidation {
  status: "experimental_evidence" | "not_validated" | "not_available";
  spearman?: { mean: number; ci95: [number, number]; n_origins: number };
  baseline_momentum?: { mean: number; ci95: [number, number]; n_origins: number };
  difference_from_momentum?: { mean: number; ci95: [number, number]; n_origins: number };
  weighting_comparison?: Record<string, unknown>;
  horizon_months?: number;
  snapshot_id?: string;
  document?: string;
  reason?: string;
}

export interface IndexCoverage {
  geographies_with_inputs: number;
  scored: number;
  scored_share: number;
  oldest_component_period: string | null;
  latest_component_available_from: string | null;
}

export interface IndexDef {
  index: IndexName;
  label: string;
  question: string;
  kind?: "descriptive_indicator";
  methodology?: string;
  limitations?: string[];
  validation?: IndexValidation;
  components?: IndexComponentDef[];
  combines?: IndexPartDef[];
  minimum_parts?: number;
}

export interface IndexCatalog {
  version: string;
  status: string;
  data: IndexDef[];
  geo_types: ("county" | "metro")[];
  minimum_geographies_per_component: number;
  minimum_component_share: number;
  acs_products: Record<string, string>;
  acs_max_cv_pct: number;
  notes: string[];
}

export interface PropertyTransactionRecord {
  transaction_id: string;
  parcel_id: string | null;
  geo_type: ExtendedGeoType;
  geo_id: string;
  state_fips: string;
  county_fips: string;
  zcta: string | null;
  tract_geoid: string | null;
  sale_date: string;
  recorded_price_usd: number;
  price_per_sqft: number | null;
  property_type: string;
  arms_length: boolean | null;
  transaction_class: string;
  source_id: string;
  release_id: string;
  published_at: string | null;
}

export interface PropertyMetricSeriesPoint {
  period_start: string;
  period_end: string;
  period_label: string;
  value: number | null;
  unit: string;
  quality_flags: string[];
  missing_reason: string | null;
  geo_vintage: string;
  release_id: string;
}

export interface PropertyStatusJurisdiction {
  group: string;
  fips: string | null;
  name: string;
  parcel_count: number;
  parcels?: number;
  effective_date: string | null;
  input_sales?: number;
  usable?: number;
  usable_residential?: number;
  duplicates?: number;
  duplicate_records?: number;
  duplicate_sales?: number;
  excluded_missing_date?: number;
  excluded_missing_price?: number;
  excluded_nominal_price?: number;
  excluded_non_market?: number;
  excluded_multi_parcel?: number;
}

export interface PropertyStatusSource {
  source_id: string;
  kind: string;
  jurisdiction: string;
  category: string;
  terms_url: string | null;
  terms_quote: string | null;
  terms_note?: string | null;
  attribution: string | null;
  open_issue?: string | null;
  decision: string | null;
  serve_records: boolean;
}

export interface PropertyStatusCountyRow {
  county_fips: string;
  name: string | null;
  sales_read: number;
  sales_usable: number;
  residential_sales_usable: number;
  first_sale: string | null;
  last_sale: string | null;
  history: string | null;
  parcels: number;
  residential_parcels: number;
}

export interface PropertyStatusResponse {
  records_served: boolean;
  sources: PropertyStatusSource[];
  gated_sources: { source_id: string; kind: string; category: string; decision: string | null }[];
  jurisdictions: PropertyStatusJurisdiction[];
  status_counts?: { jurisdiction_group: string; status: string; sales: number }[];
  counties?: PropertyStatusCountyRow[];
  releases?: Record<string, unknown>[];
}

export interface PropertyTransactionSummary {
  geo_type: ExtendedGeoType;
  geo_id: string;
  period_label: string | null;
  transaction_count: number;
  arms_length_count: number | null;
  median_sale_price_usd: number | null;
  p25_sale_price_usd: number | null;
  p75_sale_price_usd: number | null;
  median_price_per_sqft: number | null;
  total_volume_usd: number | null;
  small_sample_warning: boolean;
  quality_flags?: string[] | null;
  source_id: string;
  release_id: string | null;
  metrics?: Record<string, PropertyMetricSeriesPoint[]>;
  status_counts_by_year?: { year: number; status: string; sales: number }[];
  residential_only_counts?: boolean;
}

export interface ParcelRecord {
  parcel_id: string;
  jurisdiction_fips: string;
  jurisdiction_name: string;
  state_fips: string;
  zcta: string | null;
  tract_geoid: string | null;
  situs_address: string | null;
  latitude: number | null;
  longitude: number | null;
  land_area_sqft: number | null;
  building_area_sqft: number | null;
  year_built: number | null;
  property_class: string | null;
  assessed_value_usd: number | null;
  tax_amount_usd: number | null;
  last_sale_date: string | null;
  last_sale_price_usd: number | null;
  effective_date: string | null;
  source_id: string;
  limitations: string[];
}

export interface IndexComponentMeta {
  component: string;
  label: string;
  definition: string;
  period: string;
  releases: string[];
  sources: string[];
  available_from: string | null;
  unit: string;
  flags: string[];
  excluded_unreliable: number;
}

export interface IndexRankedRow {
  rank: number;
  of: number;
  geo_id: string;
  name: string | null;
  score: number;
  components_used: number;
  sensitivity_range: [number, number] | null;
  component_spread: number | null;
  component_scores: Record<string, number>;
  population: number | null;
  flags: string[];
}

export interface IndexRankingData {
  index: IndexDef;
  status: string;
  geo_type: "county" | "metro";
  state: string | null;
  scored: number;
  coverage?: IndexCoverage;
  components: IndexComponentMeta[];
  unavailable_components: Record<string, string>;
  rows: IndexRankedRow[];
}

export interface GeoIndexComponent {
  component: string;
  direction: 1 | -1;
  value?: number | null;
  percentile?: number | null;
  label?: string;
  definition?: string;
  period?: string;
  releases?: string[];
  sources?: string[];
  available_from?: string | null;
  unit?: string;
  flags?: string[];
  unavailable?: string;
}

export interface GeoIndexEntry extends Omit<IndexDef, "components"> {
  score: number | null;
  rank: number | null;
  of: number;
  missing_reason?: string | null;
  components_used?: number;
  components_needed?: number;
  sensitivity_range?: [number, number] | null;
  component_spread?: number | null;
  components?: GeoIndexComponent[];
  parts?: { index: IndexName; direction: 1 | -1; score: number | null }[];
}

export interface GeoIndicesData {
  geo_type: "county" | "metro";
  geo_id: string;
  name: string | null;
  status: string;
  population: number | null;
  flags: string[];
  indices: GeoIndexEntry[];
}

export type FreshnessStatus = "fresh" | "stale_period" | "refresh_overdue" | "missing" | "no_policy";

export interface SourceFreshness {
  source_id: string;
  status: FreshnessStatus;
  problems: string[];
  cadence: string | null;
  latest_period_end: string | null;
  period_age_days: number | null;
  last_retrieved_at: string | null;
  retrieval_age_days: number | null;
  max_period_age_days: number | null;
  max_retrieval_age_days: number | null;
}

export interface FreshnessData {
  checked_on: string;
  summary: Record<FreshnessStatus, number>;
  sources: SourceFreshness[];
}

export interface ScreenValueCell {
  value: number;
  moe: number | null;
  reliability: Reliability | null;
  flags: string[];
}

export interface ScreenReleaseMeta {
  metric: string;
  category: string;
  release_id: string;
  period_end: string;
  period_label: string;
  product: string;
  source_id: string;
  geographies_with_value: number;
}

export interface ScreenData {
  config: {
    geo_type: "state" | "county" | "metro";
    geo_vintage: string;
    state: string | null;
    acs_product: string;
    reliability: "exclude_unreliable" | "include_all";
    filters: string[];
    columns: string[];
    sort: string[];
    as_of: string | null;
    snapshot_id: string;
  };
  releases: Record<string, ScreenReleaseMeta>;
  universe: number;
  matched: number;
  excluded: Record<string, number>;
  rows: { geo_id: string; name: string | null; values: Record<string, ScreenValueCell | null> }[];
}

export interface DistributionAnalyticsData {
  metric: string;
  geo_type: "state" | "county" | "metro";
  state: string | null;
  release: ScreenReleaseMeta;
  excluded_unreliable: number;
  excluded_censored?: number;
  n: number;
  minimum_n: number;
  withheld?: string;
  statistics: {
    n: number;
    mean: number;
    sd: number | null;
    min: number;
    max: number;
    percentiles: Record<string, number>;
    iqr: number;
    skewness: number | null;
    histogram: { from: number; to: number; count: number }[];
  } | null;
  outliers_total?: number;
  outlier_rule?: string;
  outliers: { geo_id: string; name: string | null; value: number; modified_z: number }[];
}

export interface RelationshipAnalyticsData {
  x: string;
  y: string;
  geo_type: "state" | "county" | "metro";
  state: string | null;
  releases: { x: ScreenReleaseMeta; y: ScreenReleaseMeta };
  excluded_unreliable: { x: number; y: number };
  excluded_censored?: { x: number; y: number };
  n: number;
  minimum_n: number;
  withheld?: string;
  period_mismatch?: string;
  association: {
    n: number;
    pearson_r: number | null;
    pearson_ci95: [number, number] | null;
    spearman_rho: number | null;
    r_squared?: number;
  } | null;
  points: { geo_id: string; name: string | null; x: number; y: number }[];
}

export type QualityState = "ok" | "unavailable" | "undated" | "unreliable" | "incomplete" | "stale";

export interface QualitySeriesRow {
  metric_code: string;
  geo_type: string;
  category: string;
  product: string;
  release_id: string;
  source_id: string;
  period_label: string;
  period_end: string;
  published_rows: number;
  with_value: number;
  graded: number;
  unreliable: number;
  use_caution: number;
  unreliable_share: number | null;
  missing_by_reason: Record<string, number>;
  availability_basis: string | null;
  available_from: string | null;
  states: QualityState[];
  by_design: boolean;
}

export interface DataQualityResponse {
  checked_on: string;
  thresholds: { unreliable_share: number; published_null_share: number };
  summary: Record<QualityState, number>;
  series_total: number;
  series: QualitySeriesRow[];
  sources: SourceFreshness[];
  undated_releases: ExcludedUndatedRelease[];
  restricted: {
    sources: { source_id: string; decision?: string | null; terms_url?: string | null }[];
    metrics: { metric_code: string; reason?: string | null }[];
  };
}

export interface PriceRiskData {
  geo_type: "nation" | "state" | "county" | "metro";
  geo_id: string;
  metric_code: string;
  release_id: string;
  history: {
    max_drawdown_pct: number;
    peak_period: string;
    trough_period: string;
    decline_quarters: number;
    recovered_period: string | null;
    recovery_quarters: number | null;
    current_from_high_pct: number;
    four_quarter_change_sd_pct: number | null;
    worst_four_quarter_change_pct: number | null;
    first_period: string;
    last_period: string;
    quarters: number;
  };
  shock_context: {
    shock_pct: number;
    markets_with_a_decline_this_deep_pct: number | null;
    markets: number;
    withheld?: string;
  }[];
  flags: string[];
}

export interface RentVsBuyResponse {
  kind: "calculator";
  assumptions: Record<string, number>;
  data: {
    monthly_principal_interest: number;
    loan_amount: number;
    upfront_cash: number;
    break_even_year: number | null;
    years: {
      year: number;
      home_value: number;
      loan_balance: number;
      owner_cost: number;
      rent: number;
      owner_net_worth: number;
      renter_net_worth: number;
      buy_minus_rent: number;
    }[];
    final: { owner_net_worth: number; renter_net_worth: number; buy_minus_rent: number };
    excluded: string[];
  };
  notes: string[];
}

export interface PropertyTransactionRecord {
  transaction_id: string;
  parcel_id: string | null;
  geo_type: ExtendedGeoType;
  geo_id: string;
  state_fips: string;
  county_fips: string;
  zcta: string | null;
  tract_geoid: string | null;
  sale_date: string;
  recorded_price_usd: number;
  price_per_sqft: number | null;
  property_type: string;
  arms_length: boolean | null;
  transaction_class: string;
  source_id: string;
  release_id: string;
  published_at: string | null;
}

export interface PropertyMetricSeriesPoint {
  period_start: string;
  period_end: string;
  period_label: string;
  value: number | null;
  unit: string;
  quality_flags: string[];
  missing_reason: string | null;
  geo_vintage: string;
  release_id: string;
}

export interface PropertyStatusJurisdiction {
  group: string;
  fips: string | null;
  name: string;
  parcel_count: number;
  parcels?: number;
  effective_date: string | null;
  input_sales?: number;
  usable?: number;
  usable_residential?: number;
  duplicates?: number;
  duplicate_records?: number;
  duplicate_sales?: number;
  excluded_missing_date?: number;
  excluded_missing_price?: number;
  excluded_nominal_price?: number;
  excluded_non_market?: number;
  excluded_multi_parcel?: number;
}

export interface PropertyStatusSource {
  source_id: string;
  kind: string;
  jurisdiction: string;
  category: string;
  terms_url: string | null;
  terms_quote: string | null;
  terms_note?: string | null;
  attribution: string | null;
  open_issue?: string | null;
  decision: string | null;
  serve_records: boolean;
}

export interface PropertyStatusCountyRow {
  county_fips: string;
  name: string | null;
  sales_read: number;
  sales_usable: number;
  residential_sales_usable: number;
  first_sale: string | null;
  last_sale: string | null;
  history: string | null;
  parcels: number;
  residential_parcels: number;
}

export interface PropertyStatusResponse {
  records_served: boolean;
  sources: PropertyStatusSource[];
  gated_sources: { source_id: string; kind: string; category: string; decision: string | null }[];
  jurisdictions: PropertyStatusJurisdiction[];
  status_counts?: { jurisdiction_group: string; status: string; sales: number }[];
  counties?: PropertyStatusCountyRow[];
  releases?: Record<string, unknown>[];
}

export interface PropertyTransactionSummary {
  geo_type: ExtendedGeoType;
  geo_id: string;
  period_label: string | null;
  transaction_count: number;
  arms_length_count: number | null;
  median_sale_price_usd: number | null;
  p25_sale_price_usd: number | null;
  p75_sale_price_usd: number | null;
  median_price_per_sqft: number | null;
  total_volume_usd: number | null;
  small_sample_warning: boolean;
  quality_flags?: string[] | null;
  source_id: string;
  release_id: string | null;
  metrics?: Record<string, PropertyMetricSeriesPoint[]>;
  status_counts_by_year?: { year: number; status: string; sales: number }[];
  residential_only_counts?: boolean;
}

export interface ParcelRecord {
  parcel_id: string;
  jurisdiction_fips: string;
  jurisdiction_name: string;
  state_fips: string;
  zcta: string | null;
  tract_geoid: string | null;
  situs_address: string | null;
  latitude: number | null;
  longitude: number | null;
  land_area_sqft: number | null;
  building_area_sqft: number | null;
  year_built: number | null;
  property_class: string | null;
  assessed_value_usd: number | null;
  tax_amount_usd: number | null;
  last_sale_date: string | null;
  last_sale_price_usd: number | null;
  effective_date: string | null;
  source_id: string;
  limitations: string[];
}

export interface SmallAreaTypeInfo {
  geo_type: SmallAreaGeoType;
  description: string;
  vintages: { geo_vintage: string; geographies: number }[];
  metrics: { metric_code: string; observations: number; with_value: number }[];
}

export interface SmallAreaGeoHit {
  geo_type: SmallAreaGeoType;
  geo_id: string;
  geo_vintage: string;
  name: string | null;
  state_fips: string | null;
  county_fips: string | null;
  tract: string | null;
  aland_sqmi: number | null;
  lat: number | null;
  lon: number | null;
  miles?: number;
}

export interface SmallAreaVintageMeta {
  geo_vintage: string;
  name: string | null;
  state_fips: string | null;
  county_fips: string | null;
  tract: string | null;
  aland_sqmi: number | null;
  awater_sqmi: number | null;
  lat: number | null;
  lon: number | null;
  gazetteer?: string | null;
}

export interface SmallAreaRelationship {
  from_type?: string;
  from_id?: string;
  from_vintage?: string;
  to_type?: string;
  to_id?: string;
  to_vintage?: string;
  aland_part_sqm?: number | null;
  share_of_from_land?: number | null;
  share_of_to_land?: number | null;
}

export interface SmallAreaLatestValue {
  metric_code: string;
  category: string;
  geo_vintage: string;
  period_label: string;
  period_end: string;
  value: number | null;
  moe: number | null;
  unit: string;
  observation_type: string;
  missing_reason: string | null;
  quality_flags: string[];
  release_id: string;
  product: string;
  available_from: string | null;
}

export interface SmallAreaDetail {
  geo_type: SmallAreaGeoType;
  geo_id: string;
  description: string;
  vintages: SmallAreaVintageMeta[];
  overlaps: SmallAreaRelationship[];
  overlapped_by: SmallAreaRelationship[];
  members?: { county: string; role: string; geo_vintage: string }[];
  latest: SmallAreaLatestValue[];
}

export interface SmallAreaSeriesRow {
  geo_type: SmallAreaGeoType;
  geo_id: string;
  geo_vintage: string;
  metric_code: string;
  category: string;
  period_label: string;
  period_start?: string;
  period_end: string;
  value: number | null;
  moe: number | null;
  unit: string;
  observation_type: string;
  missing_reason: string | null;
  quality_flags: string[];
  release_id: string;
  product: string;
  published_at: string | null;
  available_from: string | null;
  availability_basis?: string | null;
  lineage?: string | null;
}

export interface SmallAreaRankingRow {
  rank: number;
  geo_id: string;
  geo_vintage: string;
  name: string | null;
  value: number;
  moe: number | null;
  unit?: string;
  quality_flags: string[];
  state_fips: string | null;
  county_fips: string | null;
  release_id: string;
  period_label: string;
}

export interface SmallAreaRankingsData {
  geo_type: SmallAreaGeoType;
  metric: string;
  with_value: number;
  excluded_unreliable: number;
  excluded_censored: number;
  rows: SmallAreaRankingRow[];
}

export type CoverageEvidenceLevel =
  | "transaction_records"
  | "latest_sale_records"
  | "parcel_roll"
  | "loan_records"
  | "published_aggregate"
  | "modeled_estimate";

export interface CoverageRegistryRow {
  source_id: string;
  product: string;
  metric_code: string;
  geo_type: string;
  geo_vintage: string;
  observations: number;
  observations_with_value: number;
  geographies: number;
  with_value: number;
  first_period_end: string | null;
  last_period_end: string | null;
  latest_release: string | null;
  latest_with_value: number;
  latest_values: number;
  latest_unreliable: number;
  evidence_level?: CoverageEvidenceLevel;
  universe: number;
  coverage_share: number | null;
  states_50_dc: number;
  puerto_rico: number;
  missing_states: string[];
  complete: boolean;
  usage: {
    category?: string | null;
    credentials?: string | null;
    commercial_use?: string | null;
    redistribution?: string | null;
    status?: string | null;
  };
}

export type TransactionHistoryMode = "full" | "last_sale_per_parcel" | "roll_year_sales_file" | "rolling_window";

export interface TransactionCoverageCountyRow {
  county_fips: string;
  state_fips: string;
  jurisdiction_group: string;
  evidence_level?: CoverageEvidenceLevel;
  history: TransactionHistoryMode | string;
  first_year: number | null;
  last_year: number | null;
  years_published: number;
  latest_year_sales: number | null;
  tract_statistics: boolean;
  population?: number | null;
  housing_units?: number | null;
  hmda_purchase_originations?: number | null;
}

export interface TransactionCoverageDenominator {
  period_label: string;
  period_end: string;
  counties: number;
  total: number;
}

export interface TransactionCoverageMeasureSlice {
  covered: number;
  share: number;
  unmatched?: number;
}

export interface TransactionCoverageSummary {
  counties: number;
  states: number;
  county_universe: number;
  county_share: number | null;
  by_history: Record<string, number>;
  by_evidence?: Record<string, number>;
  denominators?: Record<string, TransactionCoverageDenominator>;
  coverage?: Record<
    string,
    {
      all: TransactionCoverageMeasureSlice;
      transaction_records?: TransactionCoverageMeasureSlice;
      latest_sale_records?: TransactionCoverageMeasureSlice;
    }
  >;
}

export interface TransactionCoverageResponse {
  summary: TransactionCoverageSummary;
  counties: TransactionCoverageCountyRow[];
}

export interface CoverageJurisdictionSource {
  source_id?: string | null;
  name?: string | null;
  url?: string | null;
  access?: string | null;
  commercial_use?: string | null;
  history_from?: string | number | null;
  update_frequency?: string | null;
  cost_usd?: number | null;
  checked?: string | null;
  status?: string | null;
  category?: string | null;
  approved?: boolean | null;
  terms_url?: string | null;
  attribution?: string | null;
  note?: string | null;
}

export interface CoverageJurisdictionMeasured {
  counties: number;
  population_covered: number;
  population_share: number | null;
  by_evidence: Record<string, number>;
}

export interface CoverageJurisdictionSurvey {
  checked?: string | null;
  method?: string | null;
  result?: string | null;
}

export interface CoverageJurisdictionRow {
  state_fips: string;
  name: string;
  disclosure: string;
  disclosure_basis: string;
  status: string;
  survey?: CoverageJurisdictionSurvey | null;
  sources: CoverageJurisdictionSource[];
  next_action: string | null;
  measured: CoverageJurisdictionMeasured | null;
}

export interface CoverageJurisdictionsResponse {
  checked: string;
  summary: {
    status: Record<string, number>;
    disclosure: Record<string, number>;
  };
  states: CoverageJurisdictionRow[];
  commercial: {
    vendor?: string;
    name?: string;
    cost_usd?: string | number;
    terms?: string;
    note?: string;
    [k: string]: unknown;
  }[];
  nondisclosure_alternatives?: {
    name: string;
    coverage?: string | null;
    metric_code?: string | null;
    is_not: string;
    note?: string | null;
  }[];
}

export interface FeaturePanelFeature {
  feature: string;
  family: string;
  value: number | null;
  period_end: string;
  release_id: string;
  known_from: string;
  clock: string;
}

export interface FeaturePanelData {
  geo_id: string;
  as_of: string;
  features: FeaturePanelFeature[];
}

export interface FeatureBacktestModel {
  cases: number;
  mae: number | null;
  rmse: number | null;
  mae_skill_vs_persistence: number | null;
  dm_stat: number | null;
  dm_p: number | null;
  dm_origins: number;
}

export interface FeatureBacktestData {
  panel_version: string;
  snapshot_id: string;
  clock: string;
  rows: number;
  coverage: Record<string, { counties: number; first_as_of: string }>;
  backtest: {
    cases: number;
    counties: number;
    origins: number;
    test_from: string;
    horizon_quarters: number;
    features: string[];
    models: Record<string, FeatureBacktestModel>;
    notes: string[];
  };
  seconds: number;
}

export interface CoverageSourceEntry {
  source_id: string;
  name?: string;
  category?: string;
  status?: string;
  credentials?: string;
  commercial_use?: string;
  redistribution?: string;
  terms_url?: string | null;
  notes?: string | null;
  [key: string]: unknown;
}

export interface SellerProceedsResponse {
  kind: "calculator";
  assumptions: Record<string, number>;
  data: {
    sale_price: number;
    deductions: Record<string, number>;
    total_deductions: number;
    net_proceeds: number;
    net_share_of_price_pct: number;
    excluded: string[];
  };
  notes: string[];
}

export interface CoverageDiagnosticsVintage {
  geo_vintage: string;
  expected_geographies: number | null;
  geographies_with_value: number;
  geographies_with_value_latest: number;
  latest_period_end: string | null;
  coverage_share: number | null;
  coverage_share_latest: number | null;
}

export interface CoverageDiagnosticsRow {
  source_id: string;
  geo_type: string;
  headline_vintage: string | null;
  expected_geographies: number | null;
  geographies_with_value: number | null;
  geographies_with_value_latest: number | null;
  coverage_share: number | null;
  coverage_share_latest: number | null;
  boundary_vintages: CoverageDiagnosticsVintage[];
  observations: number;
  missing_observations: number;
  suppressed_observations: number;
  derived_observations: number;
  cv_reliable: number;
  cv_use_caution: number;
  cv_unreliable: number;
  reliability: "graded" | "mostly_unreliable" | "not_graded";
  earliest_period_end: string | null;
  latest_period_end: string | null;
  first_published_at: string | null;
  latest_published_at: string | null;
  releases: number;
  missing_by_reason: Record<string, number>;
  usage: Record<string, string | number | null>;
  county_gaps: {
    current_50_dc_expected: number;
    current_50_dc_with_value: number;
    current_50_dc_share: number | null;
    missing_by_class: Record<string, number>;
    absent_examples: string[];
    absence_reason: string | null;
  } | null;
}

export interface CoverageDiagnostics {
  sources: CoverageDiagnosticsRow[];
  not_in_snapshot: { source_id: string; status: string | null; category: string | null; credentials: string | null }[];
}
