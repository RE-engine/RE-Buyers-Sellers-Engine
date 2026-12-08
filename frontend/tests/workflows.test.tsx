import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ErrorNotice } from "@/components/Async";
import { MetricCard } from "@/components/MetricCard";
import { CrossMarketScatter, spearman, ValueHistogram } from "@/components/StatCharts";
import { escapeHtml } from "@/lib/export";
import { parseWorkspaceJson, validateScreenerConfig, WORKSPACE_STORAGE_KEY } from "@/lib/workspace";
import { ApiError, getJson, invalidateApiCache } from "@/services/api";
import type { MapValue, Observation } from "@/types/api";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/screener/",
}));

describe("Workspace validation & security", () => {
  it("sanitizes unsafe bookmark links and invalid geo keys on workspace import", () => {
    const malicious = JSON.stringify({
      version: 1,
      watchlist: [
        { geo: "metro:12420", label: "Austin, TX" },
        { geo: "tract:48453001100", label: "Austin Tract 11" },
        { geo: "invalid_type:99999", label: "Bogus Geo Type" },
      ],
      bookmarks: [
        { id: "1", title: "Safe", href: "/screener/?cfg=1" },
        { id: "2", title: "XSS", href: "javascript:alert(1)" },
      ],
      notes: {
        "metro:12420": { text: "Check Austin supply permits" },
        "bad:geo": { text: "Should strip" },
      },
      preferences: { defaultGeoType: "county", defaultMinPop: 25000, excludeUnreliableByDefault: true, compactDensity: false },
    });
    const parsed = parseWorkspaceJson(malicious);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    expect(parsed.state.watchlist).toHaveLength(2);
    expect(parsed.state.watchlist.map((w) => w.geo)).toEqual(["metro:12420", "tract:48453001100"]);
    expect(parsed.state.bookmarks).toHaveLength(1);
    expect(parsed.state.bookmarks[0].href).toBe("/screener/?cfg=1");
    expect(Object.keys(parsed.state.notes)).toEqual(["metro:12420"]);
    expect(parsed.state.preferences.defaultGeoType).toBe("county");
  });

  it("rejects malformed JSON and validates screener rules cleanly", () => {
    expect(parseWorkspaceJson("{bad").ok).toBe(false);
    const cfg = validateScreenerConfig({
      geoType: "county",
      state: "48",
      minPop: 10000,
      reliabilityMode: "reliable_only",
      rules: [{ id: "r1", metric: "acs_vacancy_rate", category: "", product: "acs5", min: "1", max: "8" }],
    });
    expect(cfg.geoType).toBe("county");
    expect(cfg.state).toBe("48");
    expect(cfg.reliabilityMode).toBe("reliable_only");
    expect(cfg.rules[0].metric).toBe("acs_vacancy_rate");
    expect(WORKSPACE_STORAGE_KEY).toBe("re_analyst_workspace_v1");
  });
});

describe("Missing data, publication dates, high CV & API errors", () => {
  it("discloses unknown publication date and high-CV derived reliability in MetricCard", () => {
    const obs: Observation = {
      geo_type: "county",
      geo_id: "48301",
      geo_vintage: "census",
      geo_name: "Loving County, Texas",
      metric_code: "acs_homeownership_rate",
      category: "",
      period_label: "2020-2024",
      period_start: "2020-01-01",
      period_end: "2024-12-31",
      value: 11.1,
      moe: 8.8,
      unit: "percent",
      observation_type: "survey_estimate",
      missing_reason: null,
      quality_flags: ["derived_rate"],
      source_id: "acs",
      release_id: "acs5_2024",
      product: "acs5",
      published_at: "2026-01-29",
      available_from: null,
      first_available_from: null,
    };
    render(<MetricCard obs={obs} name="Homeownership rate" />);
    expect(screen.getByText(/Unreliable \(CV > 30%\)/)).toBeInTheDocument();
    expect(screen.getByText(/excluded by strict as-of cutoff/)).toBeInTheDocument();
  });

  it("renders request ID and 429 rate-limit feedback in ErrorNotice", () => {
    const err500 = new ApiError(500, "internal_error", "Unexpected failure", { request_id: "req-xyz" }, "req-xyz");
    const { rerender } = render(<ErrorNotice error={err500} />);
    expect(screen.getByText(/req-xyz/)).toBeInTheDocument();

    const err429 = new ApiError(429, "rate_limited", "Too many requests. Retry after 10s.", null, "req-429");
    rerender(<ErrorNotice error={err429} />);
    expect(screen.getByText(/Rate limited/)).toBeInTheDocument();
    expect(screen.getByText(/Retry after 10s/)).toBeInTheDocument();
  });

  it("supports cache invalidation cleanly", async () => {
    let calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        calls++;
        return new Response(JSON.stringify({ ok: true, count: calls }), { status: 200 });
      }),
    );
    const a = await getJson<{ count: number }>("/api/v1/health");
    const b = await getJson<{ count: number }>("/api/v1/health");
    expect(a.count).toBe(1);
    expect(b.count).toBe(1);
    invalidateApiCache("/health");
    const c = await getJson<{ count: number }>("/api/v1/health");
    expect(c.count).toBe(2);
    vi.unstubAllGlobals();
  });
});

describe("Statistical visualizations & HTML escaping", () => {
  it("computes Spearman rank correlation and renders accessible scatter table", () => {
    const pts = [
      { geoId: "1", name: "A", x: 10, y: 100 },
      { geoId: "2", name: "B", x: 20, y: 200 },
      { geoId: "3", name: "C", x: 30, y: 300 },
      { geoId: "4", name: "D", x: 40, y: 400 },
    ];
    expect(spearman(pts)).toBeCloseTo(1.0, 5);
    render(<CrossMarketScatter points={pts} xLabel="Income" yLabel="Home Value" xUnit="USD" yUnit="USD" geoType="metro" />);
    expect(screen.getByText(/Association only \(not causal or predictive\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Accessible table" }));
    expect(screen.getByText("A")).toBeInTheDocument();
  });

  it("detects IQR outliers without treating nulls as zero", () => {
    const rows: MapValue[] = [
      ...Array.from({ length: 10 }, (_, i) => ({
        geo_id: String(100 + i),
        geo_vintage: "c",
        period_label: "2024",
        value: 10 + i,
        moe: null,
        unit: "percent",
        missing_reason: null,
        cv: null,
        reliability: null,
      })),
      { geo_id: "999", geo_vintage: "c", period_label: "2024", value: 95, moe: null, unit: "percent", missing_reason: null, cv: null, reliability: null },
      { geo_id: "998", geo_vintage: "c", period_label: "2024", value: null, moe: null, unit: "percent", missing_reason: "not_published", cv: null, reliability: null },
    ];
    render(
      <ValueHistogram
        rows={rows}
        label="Vacancy"
        unit="percent"
        geoType="county"
        names={new Map([["999", "Outlier County"]])}
      />,
    );
    expect(screen.getByText(/Outlier County: 95\.0%/)).toBeInTheDocument();
    expect(screen.getByText(/Null\/Unavailable/)).toBeInTheDocument();
  });

  it("escapes HTML special characters in exported report markup", () => {
    expect(escapeHtml('<script>alert("x")</script>')).toBe("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;");
  });
});

// Touch act to keep import clean
void act;
