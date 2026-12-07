import { describe, expect, it } from "vitest";
import { parseGeoList } from "@/components/CompareResult";
import { binOrder } from "@/components/Distribution";
import { niceTicks } from "@/components/LineChart";
import { apiUrl } from "@/services/api";
import { defaultCategoryForMetric, flagText, formatGrowth, formatMoe, formatValue, reliabilityOf } from "@/lib/format";
import { summarizeReleases } from "@/lib/releases";
import { parseGeo } from "@/lib/selection";
import { classOf } from "@/maps/MarketMap";
import type { Release } from "@/types/api";

describe("formatValue", () => {
  it("formats units and keeps null distinct from zero", () => {
    expect(formatValue(null, "percent")).toBe("Unavailable");
    expect(formatValue(Number.NaN, "USD")).toBe("Unavailable");
    expect(formatValue(0, "percent")).toBe("0.0%");
    expect(formatValue(0, "persons")).toBe("0");
    expect(formatValue(459900, "USD")).toBe("$459,900");
    expect(formatValue(143, "thousand USD")).toBe("$143,000");
    expect(formatValue(-0.3, "percentage points")).toBe("-0.3 pp");
    expect(formatValue(0.52, "proportion")).toBe("52.0%");
    expect(formatMoe(null, "USD")).toBeNull();
    expect(formatMoe(9430, "USD")).toBe("±$9,430");
    expect(formatGrowth(0.0249)).toBe("+2.5%");
    expect(formatGrowth(null)).toBe("Unavailable");
  });
  it("hides internal flags", () => {
    expect(flagText("cv:reliable")).toBeNull();
    expect(flagText("vintage_2025")).toBeNull();
    expect(flagText("derived_from_metropolitan_divisions")).toContain("metropolitan division");
    expect(flagText("division_weights:acs5_2019p")).toBe("Divisions weighted by owner-occupied units, ACS 5-year 2019p");
    expect(flagText("age_not_reported:46")).toBe("Age not reported: 46");
  });
});

describe("helpers", () => {
  it("orders distribution bins numerically", () => {
    const bins = ["Total!!$200,000 or more", "Total!!$10,000 to $14,999", "Total!!Less than $10,000", "Total!!$100,000 to $124,999"];
    expect([...bins].sort((a, b) => binOrder(a) - binOrder(b))).toEqual([
      "Total!!Less than $10,000", "Total!!$10,000 to $14,999", "Total!!$100,000 to $124,999", "Total!!$200,000 or more"]);
    expect(["65-74", ">74", "<25", "25-34"].sort((a, b) => binOrder(a) - binOrder(b))).toEqual(["<25", "25-34", "65-74", ">74"]);
  });
  it("classes map values by quintile and keeps unavailable apart", () => {
    const b = [10, 20, 30, 40];
    expect([5, 10, 15, 40, 41].map((v) => classOf(v, b))).toEqual([0, 0, 1, 3, 4]);
    expect(classOf(null, b)).toBe(-1);
    expect(classOf(0, b)).toBe(0);
  });
  it("covers the data range with nice ticks", () => {
    const t = niceTicks(0.87, 1.63);
    expect(t[0]).toBeLessThanOrEqual(0.87);
    expect(t.at(-1)).toBeGreaterThanOrEqual(1.63);
    expect(niceTicks(5, 5).length).toBeGreaterThan(1);
  });
  it("parses and validates geography selections", () => {
    expect(parseGeo("metro:12420")).toEqual({ type: "metro", id: "12420" });
    expect(parseGeo("tract:1")).toBeNull();
    expect(parseGeo("metro:12420;drop")).toBeNull();
    expect(parseGeoList("metro:12420,county:48453,metro:12420,bad,state:48,state:06,state:01,state:02")).toEqual([
      "metro:12420", "county:48453", "state:48", "state:06", "state:01"]);
  });
  it("builds API urls without empty params and repeats arrays", () => {
    expect(apiUrl("/compare", { geo: ["a:1", "b:2"], metric: "m", as_of: null, product: "" })).toBe("/api/v1/compare?geo=a%3A1&geo=b%3A2&metric=m");
  });
  it("summarizes releases by source", () => {
    const r = (source_id: string, published_at: string | null, available_from: string | null) =>
      ({ source_id, release_id: "x", published_at, available_from, retrieved_at: "2026-12-05T00:00:00Z" }) as Release;
    const s = summarizeReleases([r("acs", "2025-09-11", "2025-09-11"), r("acs", "2026-10-29", "2026-10-29"), r("irs_soi_migration", null, null)]);
    expect(s).toEqual([
      { source: "acs", releases: 2, latestPublished: "2026-10-29", latestAvailable: "2026-10-29", latestRetrieved: "2026-12-05T00:00:00Z", unknownDates: 0 },
      { source: "irs_soi_migration", releases: 1, latestPublished: null, latestAvailable: null, latestRetrieved: "2026-12-05T00:00:00Z", unknownDates: 1 },
    ]);
  });
  it("computes CV reliability fallback for derived ACS ratios lacking cv flags", () => {
    expect(reliabilityOf([], 11.1, 8.8)).toBe("unreliable"); // Loving County homeownership rate (CV=48.2%)
    expect(reliabilityOf([], 50, 20)).toBe("use_caution"); // CV = 24.3%
    expect(reliabilityOf([], 100, 10)).toBe("reliable"); // CV = 6.1%
    expect(reliabilityOf(["cv:unreliable"], 100, 1)).toBe("unreliable");
  });
  it("resolves sub-annual default frequency categories cleanly", () => {
    expect(defaultCategoryForMetric("bps_units_total", null)).toBe("");
    expect(defaultCategoryForMetric("bps_units_total", "monthly")).toBe("monthly");
    expect(defaultCategoryForMetric("qcew_employment", "quarterly")).toBe("quarterly");
    expect(defaultCategoryForMetric("fhfa_hpi_po_sa", "monthly")).toBe("monthly");
    expect(defaultCategoryForMetric("fhfa_hpi_po_sa", null)).toBe("quarterly");
  });
});

import { ApiError } from "@/services/api";
import { zText } from "@/components/SegmentPeers";

describe("ApiError requestId", () => {
  it("stores optional requestId for operator triage", () => {
    const err = new ApiError(500, "internal_error", "boom", { request_id: "req-abc123" }, "req-abc123");
    expect(err.requestId).toBe("req-abc123");
  });
});

describe("zText", () => {
  it("describes standardized positions without judging them", () => {
    expect(zText(0.1)).toBe("about average");
    expect(zText(-0.5)).toBe("somewhat below average");
    expect(zText(1.2)).toBe("well above average");
    expect(zText(-2)).toBe("far below average");
  });
});
