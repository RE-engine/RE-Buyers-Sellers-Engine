import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { EventStudyChart } from "@/components/intelligence/EventStudyChart";
import { ExpansionDashboard } from "@/components/intelligence/ExpansionDashboard";
import { PremiumChart } from "@/components/intelligence/PremiumChart";
import { SchoolDistrictDashboard } from "@/components/intelligence/SchoolDistrictDashboard";

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ replace: vi.fn() }),
  usePathname: () => "/expansion/",
}));

describe("EventStudyChart", () => {
  it("renders dynamic profile and toggles accessible table view", () => {
    render(
      <EventStudyChart
        periodUnit="quarters"
        title="Test dynamic profile"
        points={[
          { event_time: -2, treated_mean: 0.01, control_mean: 0.01, abnormal_mean: 0.0, se: 0.005, ci_95_low: -0.01, ci_95_high: 0.01 },
          { event_time: -1, treated_mean: 0.0, control_mean: 0.0, abnormal_mean: 0.0, se: 0.0, ci_95_low: 0.0, ci_95_high: 0.0 },
          { event_time: 0, treated_mean: 0.03, control_mean: 0.01, abnormal_mean: 0.02, se: 0.005, ci_95_low: 0.01, ci_95_high: 0.03 },
        ]}
      />,
    );
    expect(screen.getByRole("img")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show table" }));
    expect(screen.getByText("0 (t0)")).toBeInTheDocument();
    expect(screen.getByText("2.00%")).toBeInTheDocument();
  });
});

describe("PremiumChart", () => {
  it("renders residual differentials and toggles table view", () => {
    render(
      <PremiumChart
        title="Residual differentials"
        districts={[
          {
            geo_id: "4800001",
            geo_type: "school_district_unified",
            district_name: "Test ISD",
            market_id: "12420",
            actual_home_value_usd: 420000,
            actual_home_value_moe_usd: 12000,
            expected_home_value_usd: 390000,
            residual_log: 0.074,
            residual_pct: 7.7,
            uncertainty_90_pct: [-1.2, 16.6],
            institutional_flagged: false,
            boundary_unstable: false,
          },
        ]}
      />,
    );
    expect(screen.getByRole("img")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Show table" }));
    expect(screen.getByText("Test ISD")).toBeInTheDocument();
    expect(screen.getByText("+7.7%")).toBeInTheDocument();
  });
});

describe("Dashboard guardrails", () => {
  it("displays research-only and unverified-jobs warnings on ExpansionDashboard", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<ExpansionDashboard />);
    expect(screen.getByText(/Research-only · Owner gates D1–D5 open/)).toBeInTheDocument();
    expect(screen.getByText(/company-announced, unverified/i)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("displays deferred-outcomes and 10% institutional flag guardrails on SchoolDistrictDashboard", () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise(() => {})));
    render(<SchoolDistrictDashboard />);
    expect(screen.getByText(/Proposed D1–D3 pending · Outcomes deferred/)).toBeInTheDocument();
    expect(screen.getByText(/deferred pending formal scope approval/i)).toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});

describe("Expansion page owner gate", () => {
  it("shows the pending owner decisions instead of the dashboard when the API refuses", async () => {
    const { default: ExpansionPage } = await import("@/app/expansion/page");
    const body = { error: { code: "owner_approval_pending", message: "Corporate expansion output is research-only until the owner decides D1-D5.", details: null } };
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status: 403, headers: { "content-type": "application/json" } }))));
    render(<ExpansionPage />);
    expect(await screen.findByTestId("expansion-gate")).toHaveTextContent("Awaiting owner approval");
    expect(screen.getByTestId("expansion-gate")).toHaveTextContent("UI exposure (D5)");
    expect(screen.queryByText(/announcement register/)).not.toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});
