import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import CoverageCommandCenterPage from "@/app/coverage/page";
import ListingsIntelligencePage from "@/app/listings/page";
import ParcelExplorerPage from "@/app/parcels/page";
import RentalsIntelligencePage from "@/app/rentals/page";
import PropertyTransactionsPage from "@/app/transactions/page";
import CensusTractsPage from "@/app/tracts/page";
import ZctaIntelligencePage from "@/app/zcta/page";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { MetricCard } from "@/components/MetricCard";
import { VirtualTable } from "@/components/VirtualTable";
import { formatObservationValue } from "@/lib/format";
import { buildGeoBreadcrumbs, GEO_HIERARCHY_LEVELS } from "@/lib/geoHierarchy";
import { parseExtendedGeo } from "@/lib/selection";
import { bboxIntersects, bboxOfGeometry, REGION_BOUNDS, simplifyGeometry } from "@/maps/geometryScale";
import type { Observation } from "@/types/api";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/coverage/",
}));

vi.mock("@/components/Async", async () => {
  const actual = await vi.importActual<typeof import("@/components/Async")>("@/components/Async");
  return {
    ...actual,
    useMetrics: () => ({
      list: [
        { metric_code: "acs_median_gross_rent", name: "Median gross rent", source: "acs", unit: "USD", universe: null, aggregation: null, observation_type: null, priority: null, caveat: null, label: null, status: "proposed", observations: 3200 },
        { metric_code: "rdc_active_listing_count", name: "Active listing count", source: "realtor_inventory", unit: "count", universe: null, aggregation: null, observation_type: null, priority: null, caveat: null, label: null, status: "blocked_pending_owner_decision", observations: 0 },
      ],
      byCode: {
        acs_median_gross_rent: { metric_code: "acs_median_gross_rent", name: "Median gross rent", source: "acs", unit: "USD", universe: null, aggregation: null, observation_type: null, priority: null, caveat: "Cash rent incl. utilities", label: null, status: "proposed", observations: 3200 },
        rdc_active_listing_count: { metric_code: "rdc_active_listing_count", name: "Active listing count", source: "realtor_inventory", unit: "count", universe: null, aggregation: null, observation_type: null, priority: null, caveat: null, label: null, status: "blocked_pending_owner_decision", observations: 0 },
      },
      name: (c: string) => c,
      loading: false,
      error: null,
    }),
  };
});

describe("Cap-code formatting and censored observations (Phase 16)", () => {
  it("formats Census top-coded and bottom-coded rent, tax, income, and home value encodings", () => {
    expect(formatObservationValue(3501, "USD", ["top_coded"], "acs_median_gross_rent")).toBe("$3,500+");
    expect(formatObservationValue(99, "USD", ["bottom_coded"], "acs_median_gross_rent")).toBe("<$100");
    expect(formatObservationValue(10001, "USD", ["top_coded"], "acs_median_real_estate_taxes")).toBe("$10,000+");
    expect(formatObservationValue(199, "USD", ["bottom_coded"], "acs_median_real_estate_taxes")).toBe("<$200");
    expect(formatObservationValue(250001, "USD", ["top_coded"], "acs_median_household_income")).toBe("$250,000+");
    expect(formatObservationValue(3000001, "USD", ["top_coded"], "acs_median_home_value")).toBe("$3,000,000+");
  });

  it("renders $3,500+ in MetricCard for top-coded gross rent", () => {
    const obs: Observation = {
      geo_type: "county",
      geo_id: "36061",
      geo_vintage: "census",
      geo_name: "New York County, New York",
      metric_code: "acs_median_gross_rent",
      category: "",
      period_label: "2024",
      period_start: "2024-01-01",
      period_end: "2024-12-31",
      value: 3501,
      moe: null,
      unit: "USD",
      observation_type: "survey_estimate",
      missing_reason: null,
      quality_flags: ["top_coded"],
      source_id: "acs",
      release_id: "acs1_2024",
      product: "acs1",
      published_at: "2025-09-11",
      available_from: "2025-09-11",
      first_available_from: "2025-09-11",
    };
    render(<MetricCard obs={obs} name="Median gross rent" />);
    expect(screen.getByTestId("metric-value")).toHaveTextContent("$3,500+");
  });
});

describe("Nationwide geographic hierarchy & non-nesting rules (Phase 3)", () => {
  it("builds breadcrumbs across Alaska, Hawaii, Connecticut, ZCTAs, and Census tracts", () => {
    const ak = buildGeoBreadcrumbs("county", "02020", "Anchorage Municipality, Alaska");
    expect(ak.nodes.map((n) => n.geoId)).toEqual(["1", "02", "02020"]);

    const hi = buildGeoBreadcrumbs("county", "15003", "Honolulu County, Hawaii");
    expect(hi.nodes.map((n) => n.geoId)).toEqual(["1", "15", "15003"]);

    const ct = buildGeoBreadcrumbs("county", "09110", "Capitol Planning Region, CT");
    expect(ct.warnings[0]).toMatch(/Connecticut replaced legacy counties/i);

    const zcta = buildGeoBreadcrumbs("zcta", "99501");
    expect(zcta.warnings[0]).toMatch(/ZCTAs cross county and state boundaries/i);

    const tract = buildGeoBreadcrumbs("tract", "48453001100");
    expect(tract.nodes.map((n) => n.geoId)).toEqual(["1", "48", "48453", "48453001100"]);
  });

  it("parses extended geographic types and renders GeoBreadcrumbs", () => {
    expect(parseExtendedGeo("zcta:96815")).toEqual({ type: "zcta", id: "96815" });
    expect(parseExtendedGeo("tract:15003003403")).toEqual({ type: "tract", id: "15003003403" });
    expect(GEO_HIERARCHY_LEVELS.length).toBeGreaterThanOrEqual(11);
    render(<GeoBreadcrumbs geoType="county" geoId="15003" geoName="Honolulu County, HI" />);
    expect(screen.getByText(/Hawaii \(15\)/)).toBeInTheDocument();
  });
});

describe("Scalable map geometry & VirtualTable performance (Phases 4 & 19)", () => {
  it("simplifies dense polygon rings and computes spatial bbox intersections incl. AK/HI", () => {
    const ring = Array.from({ length: 100 }, (_, i) => [-120 + i * 0.001, 35 + Math.sin(i) * 0.001]);
    ring.push(ring[0]);
    const poly = { type: "Polygon" as const, coordinates: [ring] };
    const simplified = simplifyGeometry(poly, 0.04);
    expect(simplified.type).toBe("Polygon");
    if (simplified.type === "Polygon") {
      expect(simplified.coordinates[0].length).toBeLessThan(ring.length);
    }

    const hawaiiPoly = { type: "Polygon" as const, coordinates: [[[-158.2, 21.2], [-157.6, 21.2], [-157.6, 21.7], [-158.2, 21.7], [-158.2, 21.2]]] };
    const box = bboxOfGeometry(hawaiiPoly);
    expect(bboxIntersects(box, REGION_BOUNDS.hawaii)).toBe(true);
    expect(bboxIntersects(box, REGION_BOUNDS.contiguous)).toBe(false);
    expect(bboxIntersects(box, REGION_BOUNDS.all_us)).toBe(true);
  });

  it("virtualizes 33,772 ZCTA rows while keeping DOM row count bounded", () => {
    const bigRows = Array.from({ length: 33_772 }, (_, i) => ({
      id: String(10000 + i),
      name: `ZCTA ${10000 + i}`,
      val: 100_000 + i,
    }));
    render(
      <VirtualTable
        rows={bigRows}
        rowKey={(r) => r.id}
        maxHeight={400}
        rowHeight={36}
        testId="big-zcta-table"
        columns={[
          { key: "id", header: "ZCTA", render: (r) => r.id },
          { key: "name", header: "Name", render: (r) => r.name },
          { key: "val", header: "Value", className: "num", render: (r) => r.val },
        ]}
      />,
    );
    const container = screen.getByTestId("big-zcta-table");
    expect(container).toHaveAttribute("data-virtualized", "true");
    expect(container).toHaveAttribute("data-total-rows", "33772");
    const renderedRows = container.querySelectorAll("tbody tr");
    expect(renderedRows.length).toBeLessThan(50);
  });
});

describe("Nationwide pages explicit unavailable/gated rendering (Phases 2, 5-10)", () => {
  it("renders Coverage Command Center, ZCTA, Tracts, Transactions, Parcels, Listings, and Rentals cleanly", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ error: { code: "not_found", message: "missing", details: null } }), { status: 404 })),
    );

    const { unmount: u1 } = render(<CoverageCommandCenterPage />);
    expect(screen.getByText(/Nationwide Data Coverage Command Center/i)).toBeInTheDocument();
    expect(screen.getByText(/No fabricated completion percentages/i)).toBeInTheDocument();
    u1();

    const { unmount: u2 } = render(<ZctaIntelligencePage />);
    expect(screen.getByText(/USPS Postal ZIP Codes vs\. Census ZCTAs/i)).toBeInTheDocument();
    u2();

    const { unmount: u3 } = render(<CensusTractsPage />);
    expect(screen.getByText(/Small-Area Statistical Reliability & Fair-Housing Safeguards/i)).toBeInTheDocument();
    u3();

    const { unmount: u4 } = render(<PropertyTransactionsPage />);
    expect(screen.getByText(/Assessed values, asking prices, and ACS owner estimates are never treated as recorded sale prices/i)).toBeInTheDocument();
    u4();

    const { unmount: u5 } = render(<ParcelExplorerPage />);
    expect(screen.getByText(/Owner names, mailing addresses, phone numbers, and sensitive personal records are never displayed/i)).toBeInTheDocument();
    u5();

    const { unmount: u6 } = render(<ListingsIntelligencePage />);
    expect(screen.getByText(/Individual property listings are never fabricated or scraped/i)).toBeInTheDocument();
    u6();

    const { unmount: u7 } = render(<RentalsIntelligencePage />);
    expect(screen.getByText(/Nationwide Rental Market Intelligence/i)).toBeInTheDocument();
    u7();

    vi.unstubAllGlobals();
  });
});
