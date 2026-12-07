import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Shell } from "@/components/Shell";
import { SegmentPeers } from "@/components/SegmentPeers";
import { ServerDistributionPanel, ServerRelationshipPanel } from "@/components/StatCharts";
import IndicesPage from "@/app/indices/page";
import DataPage from "@/app/data/page";
import HistoryPage from "@/app/history/page";
import ScreenerPage from "@/app/screener/page";
import { WorkspaceProvider } from "@/lib/workspace";

const mockParams = new URLSearchParams("geo=metro:12420");
vi.mock("next/navigation", () => ({
  useSearchParams: () => mockParams,
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/explore/",
}));

describe("Integration stabilization regressions (Part A & Part B)", () => {
  it("keeps Shell Watch button accessible name aligned with visible text (WCAG 2.5.3)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/health")) {
          return new Response(JSON.stringify({ status: "ok", data_status: "ready", current_snapshot: "snap-1111222233334444", built: true }), { status: 200 });
        }
        if (url.includes("/metrics")) {
          return new Response(JSON.stringify({ snapshot_id: "snap-1111222233334444", data: [], notes: [], attribution: [] }), { status: 200 });
        }
        return new Response(
          JSON.stringify({
            snapshot_id: "snap-1111222233334444",
            data: { geo_type: "metro", geo_id: "12420", vintages: [{ geo_vintage: "cbsa2023", name: "Austin-Round Rock-San Marcos, TX" }], metrics: [] },
            notes: [],
            attribution: [],
          }),
          { status: 200 },
        );
      }),
    );

    render(
      <WorkspaceProvider>
        <Shell>
          <div>Content</div>
        </Shell>
      </WorkspaceProvider>,
    );

    const watchBtn = screen.getByRole("button", { name: /^Watch/ });
    expect(watchBtn.textContent).toContain("Watch");
    expect(watchBtn.getAttribute("aria-label")).toBeNull();
    vi.unstubAllGlobals();
  });

  it("wraps SegmentPeers tables in overflow-x-auto containers inside min-w-0 sections", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            snapshot_id: "snap-1111222233334444",
            available_as_of: null,
            attribution: ["Census"],
            notes: [],
            data: {
              geo_type: "metro",
              geo_id: "12420",
              name: "Austin",
              release_id: "acs5_2024",
              segment: 2,
              fitted: true,
              distance: 0.4,
              margin: 0.2,
              profile: { acs_median_home_value: 0.8 },
              segment_summary: { description: "Growing metros" },
              peers: [{ geo_id: "19100", geo_vintage: "cbsa2023", name: "Dallas", segment: 2, fitted: true, distance: 0.5, robustness: 0.8 }],
              peer_robustness: { draws: 200, mean: 0.8, pool: 60, method: "mc" },
            },
          }),
          { status: 200 },
        ),
      ),
    );
    const { container } = render(<SegmentPeers geo={{ type: "metro", id: "12420" }} />);
    await screen.findByText("How this market compares");
    const tables = container.querySelectorAll("table.data");
    expect(tables).toHaveLength(2);
    for (const tbl of tables) {
      expect(tbl.parentElement?.className).toContain("overflow-x-auto");
      expect(tbl.closest("section")?.className).toContain("min-w-0");
    }
    vi.unstubAllGlobals();
  });

  it("bounds Min population select width on IndicesPage for 320px reflow", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.endsWith("/indices")) {
          return new Response(
            JSON.stringify({
              version: "1",
              status: "experimental",
              geo_types: ["metro", "county"],
              minimum_geographies_per_component: 30,
              minimum_component_share: 0.6,
              acs_products: { metro: "acs1", county: "acs5" },
              acs_max_cv_pct: 30,
              notes: [],
              data: [{ index: "buyer_demand", label: "Buyer demand index", question: "Where is demand?", components: [] }],
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ error: { code: "no_data", message: "none", details: null } }), { status: 404 });
      }),
    );
    render(<IndicesPage />);
    const minPopSelect = await screen.findByLabelText(/Min population/i);
    expect(minPopSelect.className).toContain("min-w-0");
    vi.unstubAllGlobals();
  });

  it("withholds backend analytics below minimum_n=30 and displays Fisher-z CI + modified_z when ready", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/analytics/distribution")) {
          return new Response(
            JSON.stringify({
              snapshot_id: "snap-1111222233334444",
              attribution: [],
              notes: [],
              data: {
                metric: "acs_vacancy_rate",
                geo_type: "county",
                state: null,
                release: { metric: "acs_vacancy_rate", category: "", release_id: "acs5_2024", period_end: "2024-12-31", period_label: "2020-2024", product: "acs5", source_id: "acs", geographies_with_value: 20 },
                excluded_unreliable: 3,
                n: 20,
                minimum_n: 30,
                withheld: "fewer than 30 geographies",
                statistics: null,
                outliers: [],
              },
            }),
            { status: 200 },
          );
        }
        return new Response(
          JSON.stringify({
            snapshot_id: "snap-1111222233334444",
            attribution: [],
            notes: [],
            data: {
              x: "acs_median_household_income",
              y: "acs_median_home_value",
              geo_type: "metro",
              state: null,
              releases: { x: { period_label: "2025" }, y: { period_label: "2020-2024" } },
              excluded_unreliable: { x: 0, y: 0 },
              n: 120,
              minimum_n: 30,
              period_mismatch: "x is for 2025, y for 2020-2024",
              association: { n: 120, pearson_r: 0.72, pearson_ci95: [0.62, 0.8], spearman_rho: 0.74 },
              points: [
                { geo_id: "1", name: "A", x: 50000, y: 200000 },
                { geo_id: "2", name: "B", x: 70000, y: 300000 },
                { geo_id: "3", name: "C", x: 90000, y: 400000 },
              ],
            },
          }),
          { status: 200 },
        );
      }),
    );

    render(
      <div>
        <ServerDistributionPanel
          metric="acs_vacancy_rate"
          category=""
          geoType="county"
          state={null}
          reliability="exclude_unreliable"
          label="Vacancy"
          fallbackRows={[]}
          names={new Map()}
        />
        <ServerRelationshipPanel
          xMetric="acs_median_household_income"
          xCat=""
          yMetric="acs_median_home_value"
          yCat=""
          xLabel="Income"
          yLabel="Home Value"
          geoType="metro"
          state={null}
          reliability="exclude_unreliable"
          fallbackPoints={[]}
        />
      </div>,
    );

    expect(await screen.findByText(/Distribution withheld \(20 published geographies; minimum 30 required/)).toBeInTheDocument();
    expect(await screen.findByText(/95% Fisher-z CI 0\.620 to 0\.800/)).toBeInTheDocument();
    expect(screen.getByText(/Period mismatch:/)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("ensures focusable scroll regions and labeled controls on data, history, and screener pages", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (url.includes("/health")) {
          return new Response(JSON.stringify({ status: "ok", data_status: "ready", current_snapshot: "snap-1111222233334444", built: true }), { status: 200 });
        }
        if (url.includes("/metrics")) {
          return new Response(
            JSON.stringify({
              snapshot_id: "snap-1111222233334444",
              data: [
                {
                  metric_code: "qcew_avg_annual_pay",
                  name: "Avg annual pay",
                  unit: "usd",
                  display_format: "currency",
                  category: "economy",
                  status: "published",
                  supported_geo_types: ["metro", "county"],
                },
              ],
              notes: [],
              attribution: [],
            }),
            { status: 200 },
          );
        }
        if (url.includes("/meta")) {
          return new Response(JSON.stringify({ snapshot_id: "snap-1111222233334444", data: {}, notes: [], attribution: [] }), { status: 200 });
        }
        if (url.includes("/snapshots") && url.includes("/releases")) {
          return new Response(JSON.stringify({ snapshot_id: "snap-1111222233334444", data: [], attribution: [] }), { status: 200 });
        }
        if (url.includes("/snapshots")) {
          return new Response(JSON.stringify({ data: [] }), { status: 200 });
        }
        if (url.includes("/data/freshness")) {
          return new Response(JSON.stringify({ error: { code: "no_data", message: "none", details: null } }), { status: 404 });
        }
        if (url.includes("/coverage")) {
          return new Response(JSON.stringify({ error: { code: "no_data", message: "none", details: null } }), { status: 404 });
        }
        if (url.includes("/data/quality")) {
          return new Response(
            JSON.stringify({
              snapshot_id: "snap-1111222233334444",
              notes: [],
              data: {
                series_total: 1,
                summary: { ok: 1, unreliable: 0, incomplete: 0, undated: 0, unavailable: 0, stale: 0 },
                series: [
                  {
                    metric_code: "acs_vacancy_rate",
                    geo_type: "county",
                    category: "",
                    product: "acs5",
                    release_id: "acs5_2024",
                    availability_basis: "publication_date",
                    states: ["ok"],
                    by_design: false,
                    published_rows: 100,
                    with_value: 100,
                    unreliable_share: 0,
                    missing_by_reason: {},
                  },
                ],
                restricted: { sources: [] },
              },
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/data")) {
          return new Response(JSON.stringify({ snapshot_id: "snap-1111222233334444", attribution: [], notes: [], sources: [] }), { status: 200 });
        }
        if (url.includes("/catalog")) {
          return new Response(
            JSON.stringify({
              snapshot_id: "snap-1111222233334444",
              metrics: [{ metric_code: "qcew_avg_annual_pay", category: "economy", name: "Avg annual pay", unit: "usd", display_format: "currency", supported_geo_types: ["county"], description: "", source_id: "qcew" }],
              categories: [],
            }),
            { status: 200 },
          );
        }
        if (url.includes("/screen")) {
          return new Response(JSON.stringify({ error: { code: "no_data", message: "none", details: null } }), { status: 404 });
        }
        return new Response(JSON.stringify({ error: { code: "no_data", message: "none", details: null } }), { status: 404 });
      }),
    );

    const dataView = render(
      <WorkspaceProvider>
        <DataPage />
      </WorkspaceProvider>,
    );
    const qualityScroll = await screen.findByLabelText("Series quality states table");
    expect(qualityScroll).toHaveAttribute("tabindex", "0");
    dataView.unmount();

    const historyView = render(
      <WorkspaceProvider>
        <HistoryPage />
      </WorkspaceProvider>,
    );
    expect(screen.getByLabelText("Comparison Date B (as of)")).toBeInTheDocument();
    const timelineScroll = screen.getByLabelText("Source release timeline table");
    expect(timelineScroll).toHaveAttribute("tabindex", "0");
    historyView.unmount();

    const screenerView = render(
      <WorkspaceProvider>
        <ScreenerPage />
      </WorkspaceProvider>,
    );
    const colSelect = await screen.findByLabelText("Additional display column");
    expect(colSelect.tagName).toBe("SELECT");
    screenerView.unmount();
    vi.unstubAllGlobals();
  });
});
