import { act, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import OverviewPage from "@/app/page";
import { CompareResult } from "@/components/CompareResult";
import { MetricCard } from "@/components/MetricCard";
import { QualityNotice } from "@/components/QualityNotice";
import { useApi } from "@/services/api";
import type { Comparison, Envelope, Observation } from "@/types/api";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(), useRouter: () => ({ replace: vi.fn() }), usePathname: () => "/" }));

const obs = (o: Partial<Observation>): Observation => ({
  geo_type: "county", geo_id: "48453", geo_vintage: "census", geo_name: "Travis County, Texas", metric_code: "acs_vacancy_rate",
  category: "", period_label: "2024", period_start: "2024-01-01", period_end: "2024-12-31", value: 5, moe: 1, unit: "percent",
  observation_type: "survey", missing_reason: null, quality_flags: [], source_id: "acs", release_id: "acs1_2024", product: "acs1",
  published_at: "2025-09-11", available_from: "2025-09-11", first_available_from: "2025-09-11", ...o,
});

describe("MetricCard", () => {
  it("shows null as Unavailable with its reason, never as zero", () => {
    render(<MetricCard obs={obs({ value: null, moe: null, missing_reason: "suppressed_by_source" })} name="Vacancy rate" />);
    expect(screen.getByTestId("metric-value")).toHaveTextContent("Unavailable");
    expect(screen.getByText(/Suppressed by the source/)).toBeInTheDocument();
    expect(screen.queryByText(/^0/)).not.toBeInTheDocument();
  });

  it("shows a real zero as 0", () => {
    render(<MetricCard obs={obs({ value: 0, moe: 0.4, unit: "persons" })} name="Movers" />);
    expect(screen.getByTestId("metric-value")).toHaveTextContent(/^0$/);
  });

  it("keeps reliability, caveats, source and period visible", () => {
    render(
      <MetricCard
        obs={obs({ quality_flags: ["cv:use_caution", "moe_approximate", "vintage_2025"] })}
        name="Vacancy rate"
        caveat="not a measure of shortage"
      />,
    );
    expect(screen.getByText(/Use with caution/)).toBeInTheDocument();
    expect(screen.getByText("MOE approximated from components")).toBeInTheDocument();
    expect(screen.queryByText(/vintage_2025/)).not.toBeInTheDocument();
    expect(screen.getByText(/ACS 1-year · 2024 · Census ACS/)).toBeInTheDocument();
    expect(screen.getByText("not a measure of shortage")).toBeInTheDocument();
  });
});

describe("QualityNotice", () => {
  it("renders notes, attribution and snapshot", () => {
    render(<QualityNotice notes={["One release only."]} attribution={["U.S. Census Bureau."]} snapshotId="snap-0123456789abcdef" />);
    expect(screen.getByText("One release only.")).toBeInTheDocument();
    expect(screen.getByText(/U.S. Census Bureau\./)).toBeInTheDocument();
    expect(screen.getByText("snap-0123456789abcdef")).toBeInTheDocument();
  });
});

it("shows mortgage coverage by release without mixing the national and sample counts", async () => {
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    const url = new URL(path, "http://localhost");
    if (url.pathname.endsWith("/health")) {
      return Response.json({ data_status: "ready", current_snapshot: "snap-0123456789abcdef" });
    }
    if (url.pathname.endsWith("/releases")) return Response.json({ data: [] });
    if (!url.pathname.endsWith("/coverage")) throw new Error(`Unexpected request: ${path}`);
    const metro = url.searchParams.get("geo_type") === "metro";
    const national = { release_id: "hmda_2024_national_one_year", available: metro ? 387 : 3144 };
    const sample = { release_id: "hmda_2025", available: 7 };
    return Response.json({ data: { releases: metro ? [national] : [national, sample] } });
  }));
  try {
    render(<OverviewPage />);
    const national = await screen.findByRole("row", { name: /hmda_2024_national_one_year/ });
    const sample = screen.getByRole("row", { name: /hmda_2025/ });
    expect(within(national).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["3,144", "387"]);
    expect(within(sample).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["7", "0"]);
  } finally {
    vi.unstubAllGlobals();
  }
});

describe("CompareResult", () => {
  it("shows one release, unavailable values and untestable differences", () => {
    const env: Envelope<Comparison> = {
      snapshot_id: "snap-0123456789abcdef", available_as_of: null, attribution: ["Census"], page: null, notes: ["note"],
      data: {
        release_id: "acs1_2024", product: "acs1",
        values: [obs({ value: 0.5 }), obs({ geo_id: "48491", geo_name: "Williamson County, Texas", value: null, moe: null, missing_reason: "not_published" })],
        differences: [{ a: "county:48453", b: "county:48491", difference: null, significant_90: null }],
      },
    };
    render(<CompareResult env={env} metricName="Vacancy rate" unit="percent" />);
    expect(screen.getByTestId("comparison-release")).toHaveTextContent("acs1_2024");
    const vals = screen.getAllByTestId("comparison-value").map((e) => e.textContent);
    expect(vals).toEqual(["0.5%", "Unavailable"]);
    expect(screen.getByText(/Cannot be tested/)).toBeInTheDocument();
  });

  it("does not test a county against the metro that contains it", () => {
    const env: Envelope<Comparison> = {
      snapshot_id: "snap-0123456789abcdef", available_as_of: null, attribution: ["Census"], page: null, notes: ["note"],
      data: {
        release_id: "acs1_2024", product: "acs1",
        values: [obs({ value: 0.5 }), obs({ geo_type: "metro", geo_id: "12420", geo_name: "Austin metro", value: 0.6 })],
        differences: [{ a: "county:48453", b: "metro:12420", difference: -0.1, overlap: true, significant_90: null }],
      },
    };
    render(<CompareResult env={env} metricName="Vacancy rate" unit="percent" />);
    expect(screen.getByText("Not tested (areas overlap)")).toBeInTheDocument();
    expect(screen.getByText(/share territory/)).toBeInTheDocument();
    expect(screen.queryByText(/without a margin of error/)).not.toBeInTheDocument();
  });
});

function Probe({ url }: { url: string }) {
  const s = useApi<{ v: string }>(url);
  return <p data-testid="probe">{s.loading ? "loading" : (s.data?.v ?? s.error?.code ?? "none")}</p>;
}

describe("useApi", () => {
  it("never shows the previous selection's values after the url changes", async () => {
    const pending: Record<string, (v: unknown) => void> = {};
    vi.stubGlobal("fetch", vi.fn((url: string, init: RequestInit) => new Promise((resolve, reject) => {
      init.signal?.addEventListener("abort", () => reject(Object.assign(new Error("aborted"), { name: "AbortError" })));
      pending[url] = (v) => resolve({ ok: true, json: async () => v } as Response);
    })));
    const { rerender } = render(<Probe url="/api/v1/compare?as_of=2024-01-01" />);
    await act(async () => pending["/api/v1/compare?as_of=2024-01-01"]({ v: "old" }));
    expect(screen.getByTestId("probe")).toHaveTextContent("old");
    rerender(<Probe url="/api/v1/compare?as_of=2025-01-01" />);
    // Immediately after the period changes, the old value is gone.
    expect(screen.getByTestId("probe")).toHaveTextContent("loading");
    await act(async () => pending["/api/v1/compare?as_of=2025-01-01"]({ v: "new" }));
    expect(screen.getByTestId("probe")).toHaveTextContent("new");
    vi.unstubAllGlobals();
  });

  it("turns API error bodies into coded errors", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 404, statusText: "Not Found",
      json: async () => ({ error: { code: "no_common_release", message: "none", details: null } }) }) as Response));
    render(<Probe url="/api/v1/compare" />);
    await act(async () => {});
    expect(screen.getByTestId("probe")).toHaveTextContent("no_common_release");
    vi.unstubAllGlobals();
  });
});
