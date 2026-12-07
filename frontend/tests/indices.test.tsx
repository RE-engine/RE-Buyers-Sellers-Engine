import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GeoIndicesPanel } from "@/components/GeoIndicesPanel";
import IndicesPage from "@/app/indices/page";
import { formatValue, sourceName } from "@/lib/format";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/indices/",
}));

describe("New metric formatters", () => {
  it("formats usd_nominal and new market sources", () => {
    expect(formatValue(74500, "usd_nominal")).toBe("$74,500");
    expect(sourceName("building_permits")).toContain("Building Permits");
    expect(sourceName("bls_qcew")).toContain("QCEW");
    expect(sourceName("freddie_pmms")).toContain("PMMS");
    expect(sourceName("realtor_inventory")).toContain("Gated");
  });
});

describe("IndicesPage & GeoIndicesPanel", () => {
  it("shows explicit unavailable notice when /api/v1/indices returns 404 pre-merge", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify({ error: { code: "http_error", message: "Not Found", details: null } }), {
            status: 404,
            headers: { "content-type": "application/json" },
          }),
        ),
      ),
    );
    render(<IndicesPage />);
    expect(await screen.findByText(/Market Indices endpoint pending backend merge/i)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("renders contract-compliant indices, sensitivity_range, unavailable_components, and small_population flags", async () => {
    const catalogPayload = {
      version: "1",
      status: "experimental",
      geo_types: ["county", "metro"],
      minimum_geographies_per_component: 30,
      minimum_component_share: 0.6,
      acs_products: { county: "acs5", metro: "acs1" },
      acs_max_cv_pct: 30,
      notes: ["Experimental"],
      data: [
        {
          index: "buyer_demand",
          label: "Buyer demand index",
          question: "Where is demand for housing growing fastest relative to other areas?",
          components: [{ component: "population_growth", label: "Population growth", definition: "PEP", direction: 1 }],
        },
      ],
    };
    const rankingPayload = {
      snapshot_id: "snap-1111222233334444",
      available_as_of: null,
      attribution: ["U.S. Census Bureau"],
      notes: ["Experimental"],
      page: { limit: 50, offset: 0, total: 1 },
      data: {
        index: catalogPayload.data[0],
        status: "experimental",
        geo_type: "metro",
        state: null,
        scored: 386,
        components: [
          {
            component: "population_growth",
            label: "Population growth",
            definition: "PEP",
            period: "2025",
            releases: ["pep_v2025"],
            sources: ["population_estimates"],
            available_from: "2026-03-26",
            unit: "percent",
            flags: [],
            excluded_unreliable: 0,
          },
        ],
        unavailable_components: { listing_pending_ratio: "Owner decision 18 pending" },
        rows: [
          {
            rank: 1,
            of: 386,
            geo_id: "12420",
            name: "Austin-Round Rock-San Marcos, TX",
            score: 82.4,
            components_used: 4,
            sensitivity_range: [76.2, 88.9],
            component_spread: 24.5,
            component_scores: { population_growth: 91.0 },
            population: 9200,
            flags: ["small_population"],
          },
        ],
      },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const u = String(input);
        const payload = u.endsWith("/indices") ? catalogPayload : rankingPayload;
        return Promise.resolve(new Response(JSON.stringify(payload), { status: 200, headers: { "content-type": "application/json" } }));
      }),
    );
    render(<IndicesPage />);
    expect(await screen.findByText("Austin-Round Rock-San Marcos, TX")).toBeInTheDocument();
    expect(screen.getByText("82.4")).toBeInTheDocument();
    expect(screen.getByText("76.2–88.9")).toBeInTheDocument();
    expect(screen.getByText(/Owner decision 18 pending/)).toBeInTheDocument();
    expect(screen.getByText(/small pop \(<10k\)/)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("renders GeoIndicesPanel component evidence when toggled", async () => {
    const geoPayload = {
      snapshot_id: "snap-1111222233334444",
      available_as_of: null,
      attribution: ["Census"],
      notes: ["Experimental"],
      data: {
        geo_type: "metro",
        geo_id: "12420",
        name: "Austin-Round Rock-San Marcos, TX",
        status: "experimental",
        population: 2500000,
        flags: [],
        indices: [
          {
            index: "buyer_demand",
            label: "Buyer demand index",
            question: "Where is demand growing fastest?",
            kind: "descriptive_indicator",
            limitations: ["Does not beat price momentum over 2015-2025"],
            validation: {
              status: "experimental_evidence",
              spearman: { mean: 0.16, ci95: [-0.073, 0.394], n_origins: 8 },
              baseline_momentum: { mean: 0.431, ci95: [0.3, 0.562], n_origins: 11 },
            },
            score: 79.5,
            rank: 14,
            of: 386,
            components_used: 4,
            components_needed: 3,
            sensitivity_range: [74.0, 84.1],
            component_spread: 19.2,
            components: [
              {
                component: "population_growth",
                label: "Population growth",
                direction: 1,
                value: 2.1,
                percentile: 94.0,
                period: "2025",
                sources: ["population_estimates"],
                unit: "percent",
              },
              {
                component: "listing_pending_ratio",
                direction: 1,
                unavailable: "approval_gated_owner_18",
              },
            ],
          },
        ],
      },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(JSON.stringify(geoPayload), { status: 200, headers: { "content-type": "application/json" } }))),
    );
    render(<GeoIndicesPanel geo={{ type: "metro", id: "12420" }} />);
    expect(await screen.findByText("79.5")).toBeInTheDocument();
    expect(screen.getByText(/Sensitivity range: 74\.0–84\.1/)).toBeInTheDocument();
    expect(screen.getByText(/Spearman ρ 0\.16 \(vs momentum 0\.43\)/)).toBeInTheDocument();
    expect(screen.getByText(/Does not beat price momentum/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Inspect underlying components" }));
    expect(screen.getByText("Population growth")).toBeInTheDocument();
    expect(screen.getByText(/approval_gated_owner_18/)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});
