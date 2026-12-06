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

  it("renders B3 attendance-zone archival SABS notice and accessible tab controls on SchoolDistrictDashboard", async () => {
    const statusPayload = {
      snapshot_id: "snap-1111222233334444",
      available_as_of: null,
      attribution: [],
      notes: [],
      data: {
        status: "proposed_descriptive_only",
        school_performance_deferred: true,
        attendance_zones_blocked: true,
        attendance_zone_gap: {
          blocked_item: "B3",
          sabs_status: "discontinued_experimental",
          sabs_available_school_years: ["2013-2014", "2015-2016"],
          synthetic_boundaries_prohibited: true,
        },
        snapshot_district_counts: { school_district_unified: 10800, school_district_elementary: 1900, school_district_secondary: 470 },
        ingested_auxiliary_tables: { crosswalk: false, comparability: false, enrollment: false },
        owner_decisions_pending: { D1: "Pending", D2: "Pending", D3: "Deferred" },
      },
    };
    const rankPayload = {
      snapshot_id: "snap-1111222233334444",
      available_as_of: null,
      attribution: [],
      notes: [],
      data: {
        metric: "acs_moved_from_different_state_rate",
        geo_type: "school_district_unified",
        state: null,
        release_id: "acs5_2023",
        period_end: "2023-12-31",
        threshold_pct: 10,
        exclude_institutional: false,
        flagged_institutional_count: 0,
        rows: [],
      },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const payload = String(input).includes("/status") ? statusPayload : rankPayload;
        return Promise.resolve(new Response(JSON.stringify(payload), { status: 200, headers: { "content-type": "application/json" } }));
      }),
    );
    render(<SchoolDistrictDashboard />);
    expect(await screen.findByText(/SABS 2013-2014, 2015-2016 archival only/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Mobility Rankings/i })).toHaveAttribute("aria-controls", "sd-panel-rankings");
    expect(screen.getByRole("tabpanel")).toHaveAttribute("aria-labelledby", "sd-tab-rankings");
    vi.unstubAllGlobals();
  });
  it("distinguishes announced vs realized figures and provenance metadata on ExpansionDashboard", async () => {
    const summaryPayload = {
      snapshot_id: "snap-1111222233334444",
      available_as_of: null,
      attribution: [],
      notes: [],
      data: {
        research_only: true,
        scope: "all",
        evidence_specific_events: 1,
        evidence_accessible_events: 1,
        events_in_scope: 1,
        owner_decisions_pending: {},
        summary: {
          total_events: 1,
          international_events: 1,
          domestic_events: 0,
          by_status: { confirmed: 1 },
          by_event_type: { closure: 1 },
          by_headquarters_country: { KR: 1 },
          by_state: { "26": 1 },
          unique_metros: 1,
          unique_counties: 1,
          revised_events: 0,
          delayed_or_cancelled_history_count: 0,
          jobs_announced_total: 140,
          jobs_announced_reported_count: 1,
          jobs_announced_disclaimer: "company_announced_unverified",
          jobs_realized_total: 140,
          jobs_realized_verified_count: 1,
          closure_events: 1,
          investment_usd_total: 0,
          investment_usd_reported_count: 0,
          median_days_to_construction: null,
          median_days_to_operational: null,
          observations_with_construction_date: 0,
          observations_with_operational_date: 0,
        },
      },
    };
    const eventsPayload = {
      snapshot_id: "snap-1111222233334444",
      available_as_of: null,
      attribution: [],
      notes: [],
      data: {
        research_only: true,
        pipeline: { raw_count: 1, valid_count: 1, quarantined_count: 0, deduped_count: 1 },
        events: [
          {
            event_id: "sk-siltron-bay-city-closure-2026",
            organization: "SK Siltron CSS",
            headquarters_country: "KR",
            international: true,
            event_type: "closure",
            sector: "Semiconductor Materials",
            announced_on: "2026-07-15",
            date_precision: "month",
            expected_start: null,
            construction_started_on: null,
            opened_on: null,
            operational_on: null,
            delayed_on: null,
            revised_on: null,
            cancelled_on: null,
            delay_reason: null,
            revision_notes: null,
            jobs_announced: 140,
            investment_usd: null,
            initial_jobs_announced: null,
            initial_investment_usd: null,
            jobs_label: "company_announced_unverified",
            verification_status: "secondary_verified",
            verified_on: "2026-12-06",
            jobs_realized: 140,
            investment_realized_usd: null,
            realized_as_of: "2026-09-15",
            realized_source: "MI Q3 2026 WARN notice",
            evidence_specific: true,
            evidence_accessible: true,
            state: "26",
            county: "26017",
            metro: "13020",
            metro_title: "Bay City, MI",
            municipality: "Bay City",
            status: "confirmed",
            status_history: [],
            evidence: [
              {
                source_type: "regulatory_filing",
                url: "https://www.upjohn.org/research-highlights/michigan-layoff-tracker-2899-jobs-affected-warn-notices-third-quarter-2026",
                published_on: "2026-10-01",
                retrieved_on: "2026-12-06",
                publisher_name: "W.E. Upjohn Institute",
                url_granularity: "primary_article",
                accessibility_status: "accessible",
                http_status: 200,
              },
            ],
            supersedes: null,
            project_notes: "Facility closure",
            research_only: true,
          },
        ],
      },
    };
    const studyPayload = {
      snapshot_id: "snap-1111222233334444",
      available_as_of: null,
      attribution: [],
      notes: [],
      data: {
        kind: "empirical_research_only",
        panel_name: "fhfa_metro_quarterly",
        metric_code: "fhfa_hpi_at_nsa",
        geo_type: "metro",
        period_unit: "quarters",
        panel_periods: ["2000Q1", "2026Q3"],
        panel_geographies: 373,
        scope: "international",
        anchor: "announced_on",
        exclude_cancelled: true,
        matching: "multi_pre_covariate",
        exclude_same_state: false,
        pre: 4,
        post: 4,
        n_events: 48,
        mean_abnormal: 0.00869,
        mean_abnormal_pct: 0.869,
        se: 0.0038,
        ci_90: [0.0024, 0.015],
        ci_95: [0.0012, 0.016],
        p_value: 0.024,
        calendar_clustered_se: 0.0041,
        calendar_clustered_p_value: 0.035,
        calendar_clusters: 18,
        contaminated_controls_filtered: 1394,
        geo_not_in_panel_count: 9,
        mean_pre_gap: 0.004,
        pre_trend_p_value: 0.021,
        mde_80_pct: 1.06,
        leave_one_out_range: [0.006, 0.011],
        dynamic_profile: [],
        predictive_usefulness: {
          evaluated_events: 30,
          baseline_mae: 0.02,
          event_model_mae: 0.024,
          baseline_rmse: 0.03,
          event_model_rmse: 0.035,
          mae_improvement_pct: -19.82,
          verdict: "no_out_of_sample_gain",
        },
        excluded: [],
        warnings: ["association only"],
      },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const u = String(input);
        const payload = u.includes("/summary") ? summaryPayload : u.includes("/event-study") ? studyPayload : eventsPayload;
        return Promise.resolve(new Response(JSON.stringify(payload), { status: 200, headers: { "content-type": "application/json" } }));
      }),
    );
    render(<ExpansionDashboard />);
    expect(await screen.findByText(/Specific release/)).toBeInTheDocument();
    expect(screen.getByText(/Cluster p=0.0350/)).toBeInTheDocument();
    expect(screen.getByText(/Blocked control pairs: 1,394/)).toBeInTheDocument();
    expect(screen.getByText(/Unmatched panel geos \(MD-split CBSAs\): 9/)).toBeInTheDocument();
    expect(screen.getByText(/140 \(unverified\)/)).toBeInTheDocument();
    expect(screen.getByText(/140 \(2026-09-15\)/)).toBeInTheDocument();
    expect(screen.getAllByText(/HTTP 200/).length).toBeGreaterThanOrEqual(2);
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
