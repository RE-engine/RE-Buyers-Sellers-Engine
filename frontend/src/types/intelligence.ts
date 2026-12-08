// Dedicated response contracts for Corporate Expansion & School District Intelligence APIs.

export interface EventEvidenceItem {
  source_type: string;
  url: string;
  published_on: string;
  retrieved_on: string;
  publisher_name?: string | null;
  url_granularity?: "primary_article" | "official_project_page" | "news_index" | "unknown";
  accessibility_status?: "accessible" | "bot_blocked_or_403" | "paywall_or_auth" | "not_found" | "timeout_or_error" | "unchecked";
  http_status?: number | null;
  verified_on?: string | null;
}

export interface ExpansionEventItem {
  event_id: string;
  organization: string;
  headquarters_country: string | null;
  international: boolean;
  event_type: string;
  sector: string | null;
  announced_on: string;
  date_precision: "day" | "month";
  expected_start: string | null;
  construction_started_on: string | null;
  opened_on: string | null;
  operational_on: string | null;
  delayed_on: string | null;
  revised_on: string | null;
  cancelled_on: string | null;
  delay_reason: string | null;
  revision_notes: string | null;
  jobs_announced: number | null;
  investment_usd: number | null;
  initial_jobs_announced: number | null;
  initial_investment_usd: number | null;
  jobs_label: string;
  verification_status?: "primary_verified" | "secondary_verified" | "partially_verified" | "unverified";
  analyst_review?: "pending" | "confirmed" | "corrected" | "rejected";
  verified_on?: string | null;
  jobs_realized?: number | null;
  investment_realized_usd?: number | null;
  realized_as_of?: string | null;
  realized_source?: string | null;
  /** false when every evidence link is a site's front page or news index rather than the specific release. */
  evidence_specific?: boolean;
  evidence_accessible?: boolean;
  state: string | null;
  county: string | null;
  metro: string | null;
  metro_title: string | null;
  municipality: string | null;
  status: string;
  status_history: [string, string][];
  evidence: EventEvidenceItem[];
  supersedes: string | null;
  project_notes: string | null;
  research_only: boolean;
}

export interface ExpansionListResponse {
  research_only: boolean;
  events: ExpansionEventItem[];
  pipeline: {
    raw_count: number;
    valid_count: number;
    quarantined_count: number;
    deduped_count: number;
  };
}

export interface ExpansionSummaryResponse {
  research_only: boolean;
  scope: string;
  summary: {
    total_events: number;
    international_events: number;
    domestic_events: number;
    by_status: Record<string, number>;
    by_event_type: Record<string, number>;
    by_headquarters_country: Record<string, number>;
    by_state: Record<string, number>;
    unique_metros: number;
    unique_counties: number;
    revised_events: number;
    delayed_or_cancelled_history_count: number;
    jobs_announced_total: number;
    jobs_announced_reported_count: number;
    jobs_announced_disclaimer: string;
    jobs_realized_total?: number;
    jobs_realized_verified_count?: number;
    investment_usd_total: number;
    investment_usd_reported_count: number;
    investment_realized_usd_total?: number;
    investment_realized_verified_count?: number;
    closure_events?: number;
    by_verification_status?: Record<string, number>;
    verification_basis?: string;
    by_analyst_review?: Record<string, number>;
    analyst_confirmed_events?: number;
    accessible_evidence_count?: number;
    total_evidence_count?: number;
    median_days_to_construction: number | null;
    median_days_to_operational: number | null;
    observations_with_construction_date: number;
    observations_with_operational_date: number;
  };
  evidence_specific_events?: number;
  evidence_accessible_events?: number;
  events_in_scope?: number;
  owner_decisions_pending: Record<string, string>;
}

export interface DynamicProfilePoint {
  event_time: number;
  treated_mean: number;
  control_mean: number;
  abnormal_mean: number;
  se: number;
  ci_95_low: number;
  ci_95_high: number;
}

export interface EventStudyResponse {
  kind: string;
  panel_name: string;
  metric_code: string;
  geo_type: string;
  period_unit: string;
  panel_periods: string[];
  panel_geographies: number;
  scope: string;
  anchor: string;
  exclude_cancelled: boolean;
  matching: string;
  exclude_same_state: boolean;
  pre: number;
  post: number;
  n_events: number;
  mean_abnormal: number | null;
  mean_abnormal_pct: number | null;
  se: number | null;
  ci_90: [number, number] | null;
  ci_95: [number, number] | null;
  p_value: number | null;
  calendar_clustered_se?: number | null;
  calendar_clustered_p_value?: number | null;
  calendar_clusters?: number;
  contaminated_controls_filtered?: number;
  geo_not_in_panel_count?: number;
  mean_pre_gap: number | null;
  pre_trend_p_value: number | null;
  mde_80_pct: number | null;
  leave_one_out_range: [number, number] | null;
  dynamic_profile: DynamicProfilePoint[];
  predictive_usefulness: {
    evaluated_events: number;
    baseline_mae: number | null;
    event_model_mae: number | null;
    baseline_rmse: number | null;
    event_model_rmse: number | null;
    mae_improvement_pct: number | null;
    verdict: string;
  };
  excluded: { event_id?: string; geo?: string; t0?: number; reason: string }[];
  sensitivity_including_cancelled?: {
    n_events: number;
    mean_abnormal_pct: number | null;
    p_value: number | null;
  };
  warnings: string[];
}

export interface InstitutionalFlag {
  geo_id: string;
  armed_forces_share_pct: number | null;
  armed_forces_moe_pct: number | null;
  group_quarters_share_pct: number | null;
  group_quarters_moe_pct: number | null;
  threshold_pct: number;
  /** null: not assessed (inputs unavailable). */
  flagged: boolean | null;
  reasons: string[];
  policy_status: string;
}

export interface SchoolDistrictMarketItem {
  geo_id: string;
  geo_type: string;
  district_name: string;
  market_type: string;
  market_id: string;
  overlap_land_sqmi: number;
  district_land_share: number;
  market_land_share: number;
  population_weight: number | null;
  weight_basis: string;
  geo_vintage: string;
  institutional_flag: InstitutionalFlag;
  boundary_comparable: boolean;
  boundary_status: string;
}

export interface SchoolDistrictRankingRow {
  geo_id: string;
  geo_vintage: string;
  name: string | null;
  period_label: string;
  value: number;
  moe: number | null;
  unit: string;
  cv: number | null;
  reliability: string | null;
  rank: number;
  percentile: number;
  institutional_flag: InstitutionalFlag;
}

export interface SchoolDistrictRankingsResponse {
  metric: string;
  geo_type: string;
  state: string | null;
  release_id: string;
  period_end: string;
  threshold_pct: number;
  exclude_institutional: boolean;
  flagged_institutional_count: number;
  rows: SchoolDistrictRankingRow[];
}

export interface SchoolDistrictDetailResponse {
  geo_type: string;
  geo_id: string;
  name: string | null;
  institutional_flag: InstitutionalFlag;
  boundary_comparability: {
    geo_id: string;
    from_vintage: string;
    to_vintage: string;
    status: string;
    comparable: boolean;
    area_change_pct: number | null;
    reason: string | null;
  }[];
  cross_vintage_change: Record<string, unknown> | null;
  enrollment_vs_migration: {
    nces_enrollment: {
      universe: string;
      series: {
        school_year: string;
        fall_year: number;
        total_enrollment: number | null;
        pk_5_enrollment: number | null;
        grades_6_8_enrollment: number | null;
        grades_9_12_enrollment: number | null;
        missing_reason: string | null;
      }[];
      yoy_changes: { from_school_year: string; to_school_year: string; change: number; growth_pct: number | null }[];
      cumulative_change: { from_school_year: string; to_school_year: string; change: number; growth_pct: number | null } | null;
      caveats: string[];
    };
    acs_household_mobility: {
      universe: string;
      metrics: Record<string, { value: number | null; moe: number | null; unit: string; period_label: string }>;
    };
    universe_warning: string;
  };
  school_performance_deferred: boolean;
}

export interface PremiumDistrictRow {
  geo_id: string;
  geo_type: string;
  district_name: string | null;
  market_id: string;
  actual_home_value_usd: number;
  actual_home_value_moe_usd: number | null;
  expected_home_value_usd: number;
  residual_log: number;
  residual_pct: number;
  uncertainty_90_pct: [number, number];
  institutional_flagged: boolean | null;
  boundary_unstable: boolean;
}

export interface PremiumAnalysisResponse {
  status: string;
  research_only: boolean;
  school_performance_deferred: boolean;
  causal_premium_not_identified: boolean;
  protected_characteristics_excluded: boolean;
  market_fixed_effects?: string;
  usable_districts: number;
  markets_count: number;
  excluded_counts: Record<string, number>;
  covariates_used?: string[];
  wls_within_r2?: number;
  ols_within_r2?: number;
  wls_rmse_log?: number;
  wls_dof_adjusted_rmse_log?: number;
  within_market_clustered_se?: boolean;
  wls_vs_ols_max_coef_diff?: number;
  wls_coefficients?: {
    feature: string;
    coef: number;
    robust_se: number;
    t_stat: number | null;
    cluster_se?: number;
    cluster_t_stat?: number | null;
  }[];
  ols_coefficients?: {
    feature: string;
    coef: number;
    robust_se: number;
    t_stat: number | null;
    cluster_se?: number;
    cluster_t_stat?: number | null;
  }[];
  districts?: PremiumDistrictRow[];
  limitations?: string[];
  warnings?: string[];
  market_grouping_basis: string;
}

export interface SchoolDistrictStatusResponse {
  status: string;
  school_performance_deferred: boolean;
  attendance_zones_blocked: boolean;
  attendance_zone_gap?: {
    blocked_item: string;
    sabs_status: string;
    sabs_available_school_years: string[];
    synthetic_boundaries_prohibited: boolean;
  };
  sources_config_status?: string;
  snapshot_district_counts: Record<string, number>;
  ingested_auxiliary_tables: { crosswalk: boolean; comparability: boolean; enrollment: boolean };
  owner_decisions_pending: Record<string, string>;
}
