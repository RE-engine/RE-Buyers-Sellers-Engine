import type {
  GeoType,
  Observation,
  SeriesPoint,
  SeriesSegment,
  SmallAreaGeoType,
  SmallAreaLatestValue,
  SmallAreaSeriesRow,
} from "@/types/api";

/** Infer canonical source_id for small-area metrics (matches backend/app/api/small_areas.py). */
export function inferSmallAreaSource(metricCode: string): string {
  if (metricCode.startsWith("fhfa")) return "fhfa_hpi";
  if (metricCode.startsWith("uad_")) return "fhfa_uad";
  if (metricCode.startsWith("bps_")) return "building_permits";
  if (metricCode.startsWith("lodes_")) return "lehd_lodes";
  if (metricCode.startsWith("property_")) return "property_records";
  return "acs";
}

/** Convert a small-area profile `latest` item into an Observation compatible with MetricCard. */
export function smallAreaLatestToObservation(
  geoType: SmallAreaGeoType,
  geoId: string,
  geoName: string | null,
  item: SmallAreaLatestValue,
): Observation {
  return {
    geo_type: geoType as unknown as GeoType,
    geo_id: geoId,
    geo_vintage: item.geo_vintage,
    geo_name: geoName,
    metric_code: item.metric_code,
    category: item.category,
    period_label: item.period_label,
    period_start: item.period_end,
    period_end: item.period_end,
    value: item.value,
    moe: item.moe,
    unit: item.unit,
    observation_type: item.observation_type,
    missing_reason: item.missing_reason,
    quality_flags: item.quality_flags ?? [],
    source_id: inferSmallAreaSource(item.metric_code),
    release_id: item.release_id,
    product: item.product,
    published_at: item.available_from,
    available_from: item.available_from,
    first_available_from: item.available_from,
  };
}

/**
 * Group `/api/v1/small-areas/{type}/{id}/series` rows into un-spliced SeriesSegments keyed by
 * `product` + `geo_vintage`. Different boundary vintages (e.g. census2010 vs census2020) are never joined.
 */
export function smallAreaSeriesToSegments(rows: SmallAreaSeriesRow[], preferredCategory = ""): SeriesSegment[] {
  const bySegment = new Map<string, { product: string; geo_vintage: string; unit: string; pointsByPeriod: Map<string, SeriesPoint> }>();
  for (const r of rows) {
    if (r.category !== preferredCategory) continue;
    const key = `${r.product}|${r.geo_vintage}|${r.unit}`;
    let seg = bySegment.get(key);
    if (!seg) {
      seg = { product: r.product, geo_vintage: r.geo_vintage, unit: r.unit, pointsByPeriod: new Map() };
      bySegment.set(key, seg);
    }
    const existing = seg.pointsByPeriod.get(r.period_end);
    if (!existing || r.release_id > existing.release_id) {
      seg.pointsByPeriod.set(r.period_end, {
        period_label: r.period_label,
        period_start: r.period_start ?? r.period_end,
        period_end: r.period_end,
        value: r.value,
        moe: r.moe,
        missing_reason: r.missing_reason,
        quality_flags: r.quality_flags ?? [],
        release_id: r.release_id,
        available_from: r.available_from,
        observation_type: r.observation_type,
        availability_basis: r.availability_basis ?? undefined,
      });
    }
  }
  return [...bySegment.values()].map((seg) => ({
    product: seg.product,
    geo_vintage: seg.geo_vintage,
    unit: seg.unit,
    rule: "latest_release_only",
    points: [...seg.pointsByPeriod.values()].sort((a, b) => a.period_end.localeCompare(b.period_end)),
  }));
}

export const SMALL_AREA_CORE_METRICS = [
  "acs_population",
  "acs_households",
  "acs_median_household_income",
  "acs_median_home_value",
  "acs_median_gross_rent",
  "acs_median_contract_rent",
  "acs_median_owner_costs",
  "acs_median_real_estate_taxes",
  "acs_median_year_built",
  "acs_homeownership_rate",
  "acs_vacancy_rate",
  "acs_rental_vacancy_rate",
  "acs_homeowner_vacancy_rate",
  "acs_price_to_income",
  "acs_owner_cost_burden_share",
  "acs_renter_cost_burden_share",
  "acs_median_rent_to_income",
  "acs_mortgaged_share",
  "acs_single_family_detached_share",
  "acs_built_2010_or_later_share",
];

export const ZIP_FHFA_METRICS = ["fhfa_hpi_zip5_index", "fhfa_hpi_zip5_annual_change", "fhfa_hpi_zip5_2000_base"];
export const ZIP3_FHFA_METRICS = ["fhfa_hpi_zip3_index"];
export const TRACT_FHFA_UAD_METRICS = [
  "fhfa_hpi_tract_index",
  "fhfa_hpi_tract_annual_change",
  "uad_median_appraised_value",
  "uad_appraisal_count",
  "uad_contract_to_appraised_ratio",
  "uad_appraised_below_contract_share",
  "lodes_jobs",
];
export const PERMIT_OFFICE_METRICS = ["bps_units_total", "bps_units_single_family", "bps_units_multifamily_5plus"];

/**
 * Enforce strict point-in-time `as_of` filtering client-side on small-area observations/series items
 * (since `/api/v1/small-areas/*` currently returns snapshot rows without a server-side `as_of` filter).
 * Undated rows (`available_from === null`) and releases published after `asOf` are excluded.
 */
export function filterSmallAreaByAsOf<T extends { available_from: string | null }>(
  rows: T[],
  asOf: string | null | undefined,
): { visible: T[]; excludedCount: number; undatedCount: number } {
  const undatedCount = rows.filter((r) => !r.available_from).length;
  if (!asOf) {
    return { visible: rows, excludedCount: 0, undatedCount };
  }
  const visible = rows.filter((r) => Boolean(r.available_from && r.available_from.slice(0, 10) <= asOf));
  return { visible, excludedCount: rows.length - visible.length, undatedCount };
}
