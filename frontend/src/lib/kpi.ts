// Period-over-period comparison rules for KPI tiles. Pure functions so they can be tested without the UI.
import type { SeriesPoint, SeriesSegment } from "@/types/api";

export type Frequency = "weekly" | "monthly" | "quarterly" | "annual" | "unknown";

const DAY = 86_400_000;
const ts = (iso: string) => new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso).getTime();
const year = (iso: string) => new Date(ts(iso)).getUTCFullYear();

/** Frequency from the median spacing of period ends; no claim of monthly precision for annual data. */
export function inferFrequency(points: Pick<SeriesPoint, "period_end">[]): Frequency {
  if (points.length < 2) return "unknown";
  const gaps = points.slice(1).map((p, i) => (ts(p.period_end) - ts(points[i].period_end)) / DAY).sort((a, b) => a - b);
  const g = gaps[Math.floor(gaps.length / 2)];
  if (g <= 10) return "weekly";
  if (g <= 45) return "monthly";
  if (g <= 120) return "quarterly";
  return "annual";
}

export interface KpiComparison {
  latest: SeriesPoint;
  previous: SeriesPoint | null;
  /** Change in the value's unit; for rates this is in percentage points. */
  change: number | null;
  /** Relative change in percent; null for rates (percent units), a zero or negative base, or no previous value. */
  pctChange: number | null;
  /** How the comparison period was chosen, for display. */
  basis: string;
  frequency: Frequency;
}

const RATE_UNITS = new Set(["percent", "percentage points", "proportion", "share"]);
export const isRateUnit = (unit: string | null | undefined) => RATE_UNITS.has(unit ?? "");

/**
 * Latest value and its comparable previous value within one segment (one product, one geography vintage).
 * - ACS 5-year: only a non-overlapping window (5+ years earlier) is comparable.
 * - Weekly, monthly and quarterly series: the observation nearest one year earlier (within 45 days), so
 *   not-seasonally-adjusted series are compared like with like.
 * - Other annual series: the preceding observation; the basis names the gap if it is more than one year.
 * Points with null values are never used.
 */
export function compareLatest(segment: Pick<SeriesSegment, "product" | "unit" | "points">): KpiComparison | null {
  const pts = segment.points.filter((p) => p.value !== null && Number.isFinite(p.value));
  const latest = pts.at(-1);
  if (!latest) return null;
  const frequency = inferFrequency(pts);
  let previous: SeriesPoint | null = null;
  let basis = "No earlier comparable observation";
  if (segment.product === "acs5") {
    previous = [...pts].reverse().find((p) => year(p.period_end) <= year(latest.period_end) - 5) ?? null;
    if (previous) basis = `vs ${previous.period_label} (non-overlapping 5-year window)`;
    else basis = "No non-overlapping 5-year window yet";
  } else if (frequency === "weekly" || frequency === "monthly" || frequency === "quarterly") {
    const target = ts(latest.period_end) - 365.25 * DAY;
    let best: SeriesPoint | null = null;
    for (const p of pts) {
      if (p === latest) continue;
      const d = Math.abs(ts(p.period_end) - target);
      if (d <= 45 * DAY && (!best || d < Math.abs(ts(best.period_end) - target))) best = p;
    }
    previous = best;
    if (previous) basis = `vs ${previous.period_label} (year over year)`;
  } else if (pts.length > 1) {
    previous = pts[pts.length - 2];
    const gap = year(latest.period_end) - year(previous.period_end);
    basis = gap > 1 ? `vs ${previous.period_label} (${gap}-year gap)` : `vs ${previous.period_label}`;
  }
  const change = previous ? (latest.value as number) - (previous.value as number) : null;
  const pctChange =
    previous && !isRateUnit(segment.unit) && (previous.value as number) > 0 ? (100 * (change as number)) / (previous.value as number) : null;
  return { latest, previous, change, pctChange, basis, frequency };
}

/** Points for a sparkline: the segment's non-null values within the last `years`; null if fewer than `min` points. */
export function sparkPoints(segment: Pick<SeriesSegment, "points">, years = 10, min = 4): { t: number; v: number }[] | null {
  const pts = segment.points.filter((p) => p.value !== null && Number.isFinite(p.value));
  if (!pts.length) return null;
  const cutoff = ts(pts[pts.length - 1].period_end) - years * 365.25 * DAY;
  const out = pts.filter((p) => ts(p.period_end) >= cutoff).map((p) => ({ t: ts(p.period_end), v: p.value as number }));
  return out.length >= min ? out : null;
}

/** The segment holding the given product's most recent data (several geography vintages can exist). */
export function latestSegment<S extends Pick<SeriesSegment, "product" | "points">>(segments: S[], product?: string | null): S | null {
  const cands = segments.filter((s) => (product ? s.product === product : true) && s.points.some((p) => p.value !== null));
  if (!cands.length) return null;
  return cands.reduce((a, b) => (ts(a.points.at(-1)!.period_end) >= ts(b.points.at(-1)!.period_end) ? a : b));
}

export const RANGES = [
  ["1Y", 1],
  ["3Y", 3],
  ["5Y", 5],
  ["10Y", 10],
  ["Max", null],
] as const;
export type RangeKey = (typeof RANGES)[number][0];

/** Keep each segment's points whose period ends within `years` of the newest point across all segments. */
export function clipSegments<S extends Pick<SeriesSegment, "points">>(segments: S[], years: number | null): S[] {
  if (years === null) return segments;
  const ends = segments.flatMap((s) => s.points.map((p) => ts(p.period_end)));
  if (!ends.length) return segments;
  const cutoff = Math.max(...ends) - years * 365.25 * DAY - DAY;
  return segments.map((s) => ({ ...s, points: s.points.filter((p) => ts(p.period_end) >= cutoff) })).filter((s) => s.points.length > 0);
}

/** Rebase each segment to 100 at its first non-null value (index normalization); null when that base is not positive. */
export function rebaseSegments<S extends Pick<SeriesSegment, "points">>(segments: S[]): S[] | null {
  const out: S[] = [];
  for (const s of segments) {
    const base = s.points.find((p) => p.value !== null)?.value;
    if (base === undefined || base === null || base <= 0) return null;
    out.push({ ...s, points: s.points.map((p) => ({ ...p, value: p.value === null ? null : (100 * p.value) / base, moe: p.moe === null ? null : (100 * p.moe) / base })) });
  }
  return out;
}

/** Number of years covered by the segments, so range buttons longer than the history can be disabled. */
export function spanYears(segments: Pick<SeriesSegment, "points">[]): number {
  const ends = segments.flatMap((s) => s.points.map((p) => ts(p.period_end)));
  return ends.length ? (Math.max(...ends) - Math.min(...ends)) / (365.25 * DAY) : 0;
}
