import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import CoverageCommandCenterPage from "@/app/coverage/page";
import ListingsIntelligencePage from "@/app/listings/page";
import ParcelExplorerPage from "@/app/parcels/page";
import RentalsIntelligencePage from "@/app/rentals/page";
import PropertyTransactionsPage from "@/app/transactions/page";
import CensusTractsPage from "@/app/tracts/page";
import ZctaIntelligencePage from "@/app/zcta/page";
import { CompareResult } from "@/components/CompareResult";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { MetricCard } from "@/components/MetricCard";
import { PropertyArchitecturePanel } from "@/components/PropertyArchitecturePanel";
import { VirtualTable } from "@/components/VirtualTable";
import { flagText, formatObservationValue, formatValue, GEO_TYPE_LABEL, missingReasonText, productName, sourceName } from "@/lib/format";
import { NATIONWIDE_SOURCE_REGISTRY } from "@/lib/nationwideCatalog";
import { buildGeoBreadcrumbs, GEO_HIERARCHY_LEVELS, geoHrefForExtendedKey } from "@/lib/geoHierarchy";
import { describePropertyIdentifier, isSyntheticSaleIdentifier, JURISDICTION_ADAPTERS, mergeLiveJurisdictions } from "@/lib/propertyAdapters";
import { parseExtendedGeo, parseGeo } from "@/lib/selection";
import { filterSmallAreaByAsOf, inferSmallAreaSource, smallAreaLatestToObservation, smallAreaSeriesToSegments } from "@/lib/smallAreas";
import { bboxIntersects, bboxOfGeometry, REGION_BOUNDS, simplifyGeometry } from "@/maps/geometryScale";
import type { Comparison, Envelope, Observation, SmallAreaLatestValue, SmallAreaSeriesRow } from "@/types/api";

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
    expect(ct.warnings[0]).toMatch(/replaced legacy counties/i);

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
    expect(screen.getByText(/Separated coverage dimensions/i)).toBeInTheDocument();
    u1();

    const { unmount: u2 } = render(<ZctaIntelligencePage />);
    expect(screen.getByText(/ZCTA vs\. USPS ZIP Code Separation/i)).toBeInTheDocument();
    u2();

    const { unmount: u3 } = render(<CensusTractsPage />);
    expect(screen.getByText(/Vintage Separation, Statistical Reliability & Fair-Housing Safeguards/i)).toBeInTheDocument();
    u3();

    const { unmount: u4 } = render(<PropertyTransactionsPage />);
    expect(screen.getByText(/never treated as recorded sale prices/i)).toBeInTheDocument();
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

  it("formats UAD/BPS/small-area flags and units, routes small-area keys, and separates 2010 vs 2020 series", () => {
    expect(formatValue(1988, "year")).toBe("1988");
    expect(formatValue(2450, "USD per month")).toBe("$2,450/mo");
    expect(formatValue(2.54, "persons per household")).toBe("2.54");
    expect(flagText("appraised_value_not_sale_price")).toMatch(/not a recorded sale price/i);
    expect(flagText("permits_not_completions")).toMatch(/not housing completions/i);
    expect(geoHrefForExtendedKey("zcta:99501")).toBe("/zcta/?small_type=zcta&geo=zcta:99501");
    expect(geoHrefForExtendedKey("permit_office:48453001")).toBe("/tracts/?small_type=permit_office&geo=permit_office:48453001");
    expect(parseExtendedGeo("permit_office:48453001")?.type).toBe("permit_office");

    const latest: SmallAreaLatestValue = {
      metric_code: "acs_median_home_value",
      category: "",
      geo_vintage: "census2020",
      period_label: "2020–2024",
      period_end: "2024-12-31",
      value: 412000,
      moe: 18500,
      unit: "USD",
      observation_type: "survey_estimate",
      missing_reason: null,
      quality_flags: ["cv:reliable"],
      release_id: "acs5_2024",
      product: "acs5",
      available_from: "2026-01-29",
    };
    const obs = smallAreaLatestToObservation("zcta", "99501", "ZCTA5 99501", latest);
    expect(obs.source_id).toBe("acs");
    expect(obs.value).toBe(412000);

    const rows: SmallAreaSeriesRow[] = [
      {
        geo_type: "tract",
        geo_id: "48453001100",
        geo_vintage: "census2010",
        metric_code: "acs_median_home_value",
        category: "",
        period_label: "2015–2019",
        period_end: "2019-12-31",
        value: 350000,
        moe: 15000,
        unit: "USD",
        observation_type: "survey_estimate",
        missing_reason: null,
        quality_flags: ["cv:reliable"],
        release_id: "acs5_2019",
        product: "acs5",
        published_at: null,
        available_from: null,
      },
      {
        geo_type: "tract",
        geo_id: "48453001100",
        geo_vintage: "census2020",
        metric_code: "acs_median_home_value",
        category: "",
        period_label: "2020–2024",
        period_end: "2024-12-31",
        value: 495000,
        moe: 22000,
        unit: "USD",
        observation_type: "survey_estimate",
        missing_reason: null,
        quality_flags: ["cv:reliable"],
        release_id: "acs5_2024",
        product: "acs5",
        published_at: "2026-01-29",
        available_from: "2026-01-29",
      },
    ];
    const segs = smallAreaSeriesToSegments(rows);
    expect(segs).toHaveLength(2);
    expect(segs.map((s) => s.geo_vintage)).toEqual(["census2010", "census2020"]);
  });

  it("enforces small-area as_of client filtering, flags undated rows, distinguishes CT boundaries, and parses region", () => {
    const sample = [
      { id: "undated", available_from: null },
      { id: "past", available_from: "2023-12-14" },
      { id: "future", available_from: "2026-01-29" },
    ];
    const strict = filterSmallAreaByAsOf(sample, "2024-06-01");
    expect(strict.visible.map((x) => x.id)).toEqual(["past"]);
    expect(strict.excludedCount).toBe(2);
    expect(strict.undatedCount).toBe(1);

    const legacyCt = buildGeoBreadcrumbs("tract", "09001010100");
    expect(legacyCt.nodes.some((n) => /Fairfield County \(legacy, pre-2022\)/i.test(n.label))).toBe(true);
    expect(legacyCt.warnings[0]).toMatch(/legacy county code/i);

    const planningCt = buildGeoBreadcrumbs("tract", "09110400100");
    expect(planningCt.nodes.some((n) => /Capitol Planning Region \(2022\+\)/i.test(n.label))).toBe(true);
    expect(planningCt.warnings[0]).toMatch(/Planning Region/i);

    expect(parseGeo("region:3")).toEqual({ type: "region", id: "3" });
    expect(formatValue(650, "thousand")).toBe("650,000");
    expect(formatValue(8.4, "months")).toBe("8.4 mo");
    expect(formatValue(315, "USD per sqft")).toBe("$315/sq ft");
    expect(flagText("last_sale_per_parcel")).toMatch(/last sale per parcel/i);
    expect(flagText("new_construction_only")).toMatch(/New construction only/i);
  });

  it("warns and annotates statistically unreliable estimates (CV > 30%) in CompareResult", () => {
    const cmpEnv: Envelope<Comparison> = {
      snapshot_id: "snap-5d94e2836bf3e0e7",
      available_as_of: null,
      attribution: ["U.S. Census Bureau"],
      page: null,
      notes: [],
      data: {
        product: "acs5",
        release_id: "acs5_2024",
        values: [
          {
            geo_type: "county",
            geo_id: "48453",
            geo_vintage: "census",
            geo_name: "Travis County, TX",
            metric_code: "acs_median_home_value",
            category: "",
            period_label: "2020–2024",
            period_start: "2020-01-01",
            period_end: "2024-12-31",
            value: 520000,
            moe: 12000,
            unit: "USD",
            observation_type: "survey_estimate",
            missing_reason: null,
            quality_flags: ["cv:reliable"],
            source_id: "acs",
            release_id: "acs5_2024",
            product: "acs5",
            published_at: "2026-01-29",
            available_from: "2026-01-29",
            first_available_from: "2026-01-29",
          },
          {
            geo_type: "county",
            geo_id: "48301",
            geo_vintage: "census",
            geo_name: "Loving County, TX",
            metric_code: "acs_median_home_value",
            category: "",
            period_label: "2020–2024",
            period_start: "2020-01-01",
            period_end: "2024-12-31",
            value: 190000,
            moe: 140000,
            unit: "USD",
            observation_type: "survey_estimate",
            missing_reason: null,
            quality_flags: ["cv:unreliable"],
            source_id: "acs",
            release_id: "acs5_2024",
            product: "acs5",
            published_at: "2026-01-29",
            available_from: "2026-01-29",
            first_available_from: "2026-01-29",
          },
        ],
        differences: [{ a: "county:48453", b: "county:48301", difference: 330000, overlap: false, significant_90: true }],
      },
    };
    render(<CompareResult env={cmpEnv} metricName="Median home value" unit="USD" />);
    expect(screen.getByText(/Contains statistically unreliable estimates \(CV > 30%\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Caution: CV > 30% input/i)).toBeInTheDocument();
  });

  it("provides human-readable labels and deferred adapter entries for V9 and V10 readiness", () => {
    expect(sourceName("property_records")).toContain("12 Groups");
    expect(sourceName("census_new_residential_construction")).toBe("Census New Residential Construction");
    expect(sourceName("fhfa_nmdb")).toContain("National Mortgage Database");
    expect(sourceName("cook_county_sales")).toContain("Cook County, IL");
    expect(productName("nmdb_outstanding")).toContain("NMDB Outstanding");
    expect(flagText("origin_last_modified_header")).toContain("Last-Modified");
    expect(flagText("archive_crawl_unverified_pub_date")).toContain("unverified");

    const byId = new Map(NATIONWIDE_SOURCE_REGISTRY.map((s) => [s.sourceId, s]));
    expect(byId.get("property_records")?.accessClass).toBe("public_integrated");
    expect(byId.get("fhfa_nmdb")?.accessClass).toBe("public_integrated");
    expect(byId.get("fhfa_loan_limits")?.accessClass).toBe("public_integrated");
    expect(byId.get("lehd_lodes")?.accessClass).toBe("public_integrated");
    expect(byId.get("fema_nri")?.accessClass).toBe("public_integrated");
    expect(byId.get("cfpb_mpt")?.accessClass).toBe("public_integrated");
    expect(byId.get("il_ptax_declarations")?.accessClass).toBe("public_integrated");
    expect(byId.get("hud_fmr_il")?.accessClass).toBe("public_key_needed");
    expect(byId.get("fred")?.accessClass).toBe("public_key_needed");
    for (const integratedProp of [
      "cook_county_sales",
      "allegheny_county_sales",
      "massgis_parcels",
      "king_county_sales",
      "metrogis_parcels",
    ]) {
      expect(byId.get(integratedProp)?.accessClass).toBe("public_integrated");
    }
    for (const nextId of ["philadelphia_opa", "fhfa_hpi_archive"]) {
      expect(byId.get(nextId)?.accessClass).toBe("public_deferred");
    }
    expect(sourceName("fema_nri")).toContain("FEMA National Risk Index");
    expect(sourceName("cfpb_mpt")).toContain("CFPB Mortgage Performance Trends");
    expect(sourceName("hud_fmr_il")).toContain("HUD Fair Market Rents");
    expect(sourceName("fred")).toContain("FRED API");
    expect(productName("property_il")).toContain("Illinois DOR PTAX-203");
    expect(flagText("county_filing_onset")).toContain("e-filing onset");
    expect(formatValue(97.74, "score_0_100")).toBe("97.7 / 100");
    expect(formatValue(376349275, "USD_per_year")).toBe("$376,349,275/yr");
    expect(flagText("planning_index_not_local_assessment")).toContain("relative planning index");
    expect(flagText("od_excludes_ak_mi")).toContain("Alaska & Michigan");
    expect(flagText("incomplete_town_reporting")).toContain("lacks assessor parcel IDs");
    expect(missingReasonText("below_display_threshold")).toContain("< 30");
    expect(missingReasonText("outside_as_of_cutoff")).toContain("as_of");
  });

  it("supports V10 census_division, metro_division, LODES workplace stats, and NMDB unit/suppression semantics", () => {
    expect(GEO_TYPE_LABEL.census_division).toBe("Census division");
    expect(GEO_TYPE_LABEL.metro_division).toBe("Metropolitan division");
    expect(sourceName("lehd_lodes")).toContain("LEHD LODES8");
    expect(productName("lodes_wac")).toContain("LEHD LODES8");
    expect(inferSmallAreaSource("lodes_jobs")).toBe("lehd_lodes");
    expect(inferSmallAreaSource("lodes_jobs_by_earnings")).toBe("lehd_lodes");
    expect(parseGeo("census_division:9")).toEqual({ type: "census_division", id: "9" });
    expect(parseGeo("metro_division:35614")).toEqual({ type: "metro_division", id: "35614" });
    expect(parseExtendedGeo("metro_division:35614")).toEqual({ type: "metro_division", id: "35614" });

    const divCrumbs = buildGeoBreadcrumbs("metro_division", "35614", "New York-Jersey City-White Plains, NY-NJ", [
      { cbsa: "35620", cbsa_title: "New York-Newark-Jersey City, NY-NJ" },
    ]);
    expect(divCrumbs.nodes.some((n) => n.geoType === "metro" && n.geoId === "35620")).toBe(true);
    expect(divCrumbs.warnings[0]).toContain("not combined into parent metro");

    expect(formatValue(12450.5, "billion USD")).toBe("$12,450.5B");
    expect(formatValue(4520, "million USD")).toBe("$4,520M");
    expect(formatValue(42.5, "years")).toBe("42.5 yrs");
    expect(formatValue(756, "score")).toBe("756");
    expect(formatValue(null, "percent")).toBe("Unavailable");
    expect(flagText("nmdb_5pct_sample")).toContain("5% credit-bureau sample");
    expect(flagText("not_sale_price")).toContain("not all-buyer recorded sale price");
    expect(flagText("workplace_based")).toContain("not resident labor force");

    const ctAdapter = JURISDICTION_ADAPTERS.find((j) => j.id === "ct");
    expect(ctAdapter?.hasPersistentParcelId).toBe(false);
    expect(isSyntheticSaleIdentifier("2004-40024")).toBe(true);
    expect(isSyntheticSaleIdentifier("Hartford|2004|40024")).toBe(true);
    expect(isSyntheticSaleIdentifier("0001-0005", "ct")).toBe(true);
    expect(isSyntheticSaleIdentifier("0001-0005", "dc")).toBe(false);
    expect(describePropertyIdentifier("2004-40024", "ct").isPersistentParcel).toBe(false);
    expect(describePropertyIdentifier("2004-40024", "ct").label).toContain("Synthetic sale-record ID");
    expect(describePropertyIdentifier("0001-0005", "dc").label).toBe("Parcel 0001-0005");
  });

  it("scales dynamically across live, prepared V10, and newly added jurisdictions with 5-way price semantics", () => {
    const merged = mergeLiveJurisdictions([
      {
        group: "dc",
        fips: "11",
        name: "Washington, D.C.",
        parcel_count: 109544,
        parcels: 109544,
        effective_date: "2026-12-01",
        input_sales: 423982,
        usable: 203022,
        usable_residential: 112056,
      },
      {
        group: "future_tx_travis",
        fips: "48453",
        name: "Travis County, TX Appraisal District",
        parcel_count: 410000,
        parcels: 410000,
        effective_date: "2026-11-01",
        input_sales: 95000,
        usable: 42000,
        usable_residential: 39500,
      },
    ]);
    expect(merged.some((m) => m.spec.id === "dc" && m.live?.usable_residential === 112056)).toBe(true);
    expect(merged.some((m) => m.spec.id === "cook" && m.live === null)).toBe(true);
    expect(merged.some((m) => m.spec.id === "il" && m.live === null)).toBe(true);
    expect(merged.some((m) => m.spec.id === "ct" && m.live === null)).toBe(true);
    expect(merged.some((m) => m.spec.id === "future_tx_travis" && m.live?.parcel_count === 410000)).toBe(true);

    render(<PropertyArchitecturePanel liveJurisdictions={[]} defaultTab="jurisdictions" />);
    expect(screen.getByText(/Cook County, IL Assessor Sales & Parcels/i)).toBeInTheDocument();
    expect(screen.getByText(/Connecticut OPM Statewide Sales/i)).toBeInTheDocument();
    expect(screen.getByText(/MassGIS Massachusetts Standardized Parcels/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /5-Way Price Semantics/i }));
    expect(screen.getByText(/Recorded Deed Sale Price/i)).toBeInTheDocument();
    expect(screen.getByText(/Tax Assessed Value/i)).toBeInTheDocument();
    expect(screen.getByText(/UAD Appraised Value/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /FHFA NMDB, Loan Limits & Vintages/i }));
    expect(screen.getByText(/FHFA National Mortgage Database \(NMDB\)/i)).toBeInTheDocument();
    expect(screen.getByText(/FHFA Conforming Loan Limit/i)).toBeInTheDocument();
    expect(screen.getByText(/FHFA Historical Archive & Wayback Vintages/i)).toBeInTheDocument();
    expect(screen.getByText(/archive_crawl_unverified_pub_date/i)).toBeInTheDocument();
  });
});
