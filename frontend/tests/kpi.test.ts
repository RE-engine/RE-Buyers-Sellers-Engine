import { describe, expect, it } from "vitest";
import { formatChange, formatGrowth, formatSignedPercent, formatValue } from "@/lib/format";
import { clipSegments, compareLatest, inferFrequency, latestSegment, rebaseSegments, sparkPoints } from "@/lib/kpi";
import type { SeriesPoint, SeriesSegment } from "@/types/api";

const pt = (period_end: string, value: number | null, label = period_end.slice(0, 4)): SeriesPoint => ({
  period_label: label, period_start: period_end, period_end, value, moe: null, missing_reason: value === null ? "suppressed_by_source" : null,
  quality_flags: [], release_id: "r", available_from: null, observation_type: "observed",
});
const seg = (product: string, unit: string, points: SeriesPoint[]): SeriesSegment => ({ product, geo_vintage: "2020", unit, rule: "one_release_per_period", points });

describe("negative zero and signs", () => {
  it("never shows -0.0 or +0.0", () => {
    expect(formatValue(-0.04, "percentage points")).toBe("0.0 pp");
    expect(formatValue(0.04, "percentage points")).toBe("0.0 pp");
    expect(formatValue(-0.04, "percent")).toBe("0.0%");
    expect(formatValue(-0, "percent")).toBe("0.0%");
    expect(formatValue(-0.4, "USD")).toBe("$0");
    expect(formatGrowth(-0.0004)).toBe("0.0%");
    expect(formatSignedPercent(-0.001, 2)).toBe("0.00%");
    expect(formatChange(-0.2, "USD")).toBe("$0");
  });
  it("keeps real signs and precision", () => {
    expect(formatValue(-0.06, "percentage points")).toBe("-0.1 pp");
    expect(formatValue(1.25, "percentage points")).toBe("+1.3 pp");
    expect(formatGrowth(0.0123)).toBe("+1.2%");
    expect(formatChange(1500, "USD")).toBe("+$1,500");
    expect(formatChange(-1500, "USD")).toBe("-$1,500");
    expect(formatSignedPercent(null)).toBe("—");
  });
});

describe("compareLatest", () => {
  it("compares ACS 5-year only with a non-overlapping window", () => {
    const c = compareLatest(seg("acs5", "USD", [pt("2019-12-31", 200, "2015-2019"), pt("2023-12-31", 280, "2019-2023"), pt("2024-12-31", 300, "2020-2024")]));
    expect(c?.previous?.period_label).toBe("2015-2019");
    expect(c?.change).toBe(100);
    expect(c?.pctChange).toBeCloseTo(50);
    expect(c?.basis).toMatch(/non-overlapping/);
  });
  it("gives no ACS 5-year comparison when only overlapping windows exist", () => {
    const c = compareLatest(seg("acs5", "USD", [pt("2023-12-31", 280), pt("2024-12-31", 300)]));
    expect(c?.previous).toBeNull();
    expect(c?.change).toBeNull();
  });
  it("uses year over year for monthly data and skips nulls", () => {
    const pts = Array.from({ length: 14 }, (_, i) => pt(new Date(Date.UTC(2024, i + 1, 0)).toISOString().slice(0, 10), 4 + i * 0.1, `m${i}`));
    pts[13] = { ...pts[13], value: null };
    const c = compareLatest(seg("laus", "percent", pts));
    expect(c?.frequency).toBe("monthly");
    expect(c?.latest.period_label).toBe("m12");
    expect(c?.previous?.period_label).toBe("m0");
    expect(c?.change).toBeCloseTo(1.2);
    expect(c?.pctChange).toBeNull(); // rates change in percentage points only
  });
  it("names multi-year gaps in annual data (ACS 1-year has no 2020)", () => {
    const c = compareLatest(seg("acs1", "USD", [pt("2019-12-31", 100), pt("2021-12-31", 110)]));
    expect(c?.basis).toBe("vs 2019 (2-year gap)");
  });
  it("returns null when every value is missing", () => {
    expect(compareLatest(seg("acs1", "USD", [pt("2021-12-31", null)]))).toBeNull();
  });
  it("does not compute a relative change from a zero base", () => {
    expect(compareLatest(seg("x", "loans", [pt("2022-12-31", 0), pt("2023-12-31", 5)]))?.pctChange).toBeNull();
  });
});

describe("series helpers", () => {
  it("infers annual frequency from annual points", () => {
    expect(inferFrequency([pt("2021-12-31", 1), pt("2022-12-31", 1), pt("2023-12-31", 1)])).toBe("annual");
    expect(inferFrequency([pt("2021-12-31", 1)])).toBe("unknown");
  });
  it("needs four real points for a sparkline", () => {
    expect(sparkPoints(seg("a", "x", [pt("2021-12-31", 1), pt("2022-12-31", 2), pt("2023-12-31", null)]))).toBeNull();
    expect(sparkPoints(seg("a", "x", [1, 2, 3, 4].map((v) => pt(`202${v}-12-31`, v))))?.length).toBe(4);
  });
  it("clips to a time range without dropping the newest point", () => {
    const s = [seg("a", "x", [pt("2010-12-31", 1), pt("2020-12-31", 2), pt("2024-12-31", 3)])];
    expect(clipSegments(s, 5)[0].points.map((p) => p.value)).toEqual([2, 3]);
    expect(clipSegments(s, null)).toBe(s);
  });
  it("rebases each segment to 100 and refuses a non-positive base", () => {
    const r = rebaseSegments([seg("a", "x", [pt("2020-12-31", 50), pt("2021-12-31", null), pt("2022-12-31", 75)])]);
    expect(r?.[0].points.map((p) => p.value)).toEqual([100, null, 150]);
    expect(rebaseSegments([seg("a", "x", [pt("2020-12-31", -1)])])).toBeNull();
  });
  it("prefers the requested product's newest segment", () => {
    const a = seg("acs1", "x", [pt("2023-12-31", 1)]);
    const b = seg("acs5", "x", [pt("2024-12-31", 1)]);
    expect(latestSegment([a, b], "acs1")).toBe(a);
    expect(latestSegment([a, b])).toBe(b);
  });
});
