"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { CoverageDiagnostics } from "@/components/CoverageDiagnostics";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { VirtualTable } from "@/components/VirtualTable";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatDate, formatValue, GEO_TYPE_LABEL, productName, sourceName } from "@/lib/format";
import { GEO_HIERARCHY_LEVELS, US_STATE_NAMES } from "@/lib/geoHierarchy";
import { NATIONWIDE_SOURCE_REGISTRY, type AccessClassification } from "@/lib/nationwideCatalog";
import { useSelection } from "@/lib/selection";
import { MarketMap, type Boundaries } from "@/maps/MarketMap";
import { apiUrl, useApi } from "@/services/api";
import type {
  Coverage,
  CoverageEvidenceLevel,
  CoverageJurisdictionsResponse,
  CoverageRegistryRow,
  CoverageSourceEntry,
  DataQualityResponse,
  Envelope,
  FreshnessData,
  FreshnessStatus,
  GeographyHit,
  Health,
  MapData,
  PropertyStatusResponse,
  QualitySeriesRow,
  QualityState,
  SmallAreaTypeInfo,
  TransactionCoverageResponse,
  CoverageRelease,
} from "@/types/api";

type CoverageStatusBadge =
  | "available"
  | "missing"
  | "restricted"
  | "stale"
  | "unreliable"
  | "unsupported_level"
  | "awaiting_credentials";

const STATUS_STYLE: Record<CoverageStatusBadge, { label: string; cls: string }> = {
  available: { label: "Available", cls: "border-good/50 bg-good-soft text-good" },
  missing: { label: "Missing", cls: "border-line bg-surface-2 text-ink-2" },
  restricted: { label: "Restricted", cls: "border-warn/50 bg-warn-soft text-warn" },
  stale: { label: "Stale", cls: "border-warn/50 bg-warn-soft text-warn" },
  unreliable: { label: "Statistically unreliable", cls: "border-critical/50 bg-critical-soft text-critical" },
  unsupported_level: { label: "Unsupported geographic level", cls: "border-line bg-surface-2 text-ink-2" },
  awaiting_credentials: { label: "Awaiting credentials", cls: "border-warn/50 bg-warn-soft text-warn" },
};

const ACCESS_LABEL: Record<AccessClassification, string> = {
  public_integrated: "Public (Integrated)",
  public_key_needed: "Public (Key Needed)",
  public_deferred: "Public (Decision Pending)",
  gated_owner_decision: "Gated (Owner Decision)",
  non_commercial_only: "Non-Commercial Only",
  commercial_license_required: "Commercial License Req.",
};

const EVIDENCE_LABEL: Record<CoverageEvidenceLevel, string> = {
  transaction_records: "Transaction Records (Deed Sales)",
  latest_sale_records: "Latest-Sale-Only Roll (Property Roll)",
  parcel_roll: "Parcel Roll (Tax Assessments)",
  loan_records: "Loan Records (HMDA)",
  published_aggregate: "Published Aggregate / Index",
  modeled_estimate: "Modeled Estimate / Index (PEP, FEMA NRI)",
};

const JURISDICTION_STATUS_LABEL: Record<string, string> = {
  integrated_statewide: "Integrated (Statewide)",
  integrated_partial: "Integrated (Partial)",
  candidate: "Open Candidate",
  blocked: "Blocked / Terms",
  nondisclosure: "Non-Disclosure State",
  no_source_found: "Surveyed (No Free Feed Found)",
  not_surveyed: "Not Surveyed",
};

const HISTORY_MODE_LABEL: Record<string, string> = {
  full: "Full Deed History",
  last_sale_per_parcel: "Latest-Sale-Only Roll",
  roll_year_sales_file: "Single Roll-Year Sales File",
  rolling_window: "Rolling Multi-Year Window",
};

function StatusChip({ status }: { status: CoverageStatusBadge }) {
  const s = STATUS_STYLE[status];
  return <span className={`inline-block rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${s.cls}`}>{s.label}</span>;
}

export default function CoverageCommandCenterPage() {
  const sel = useSelection();
  const metrics = useMetrics();

  const [mapMetric, setMapMetric] = useState("acs_median_home_value");
  const [selectedState, setSelectedState] = useState<string | null>(null);
  const [stateSearch, setStateSearch] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [indicatorQuery, setIndicatorQuery] = useState("");
  const [geoFilter, setGeoFilter] = useState("");
  const [periodFilter, setPeriodFilter] = useState("");
  const [freshnessFilter, setFreshnessFilter] = useState<FreshnessStatus | "">("");
  const [reliabilityFilter, setReliabilityFilter] = useState<QualityState | "">("");
  const [accessFilter, setAccessFilter] = useState<AccessClassification | "">("");
  const [regGeoFilter, setRegGeoFilter] = useState("");
  const [regProductFilter, setRegProductFilter] = useState("");
  const [regSourceFilter, setRegSourceFilter] = useState("");
  const [regEvidenceFilter, setRegEvidenceFilter] = useState("");
  const [regQuery, setRegQuery] = useState("");
  const [txGroupFilter, setTxGroupFilter] = useState("");
  const [txHistoryFilter, setTxHistoryFilter] = useState("");
  const [txEvidenceFilter, setTxEvidenceFilter] = useState("");
  const [jurStatusFilter, setJurStatusFilter] = useState("");
  const [jurDisclosureFilter, setJurDisclosureFilter] = useState("");

  const health = useApi<Health>(apiUrl("/health"));
  const freshness = useApi<Envelope<FreshnessData>>(apiUrl("/data/freshness", { snapshot_id: sel.snapshot }));
  const quality = useApi<Envelope<DataQualityResponse>>(apiUrl("/data/quality", { snapshot_id: sel.snapshot }));
  const coverageRegistry = useApi<Envelope<CoverageRegistryRow[]>>(apiUrl("/coverage/registry", { snapshot_id: sel.snapshot }));
  const txCoverage = useApi<Envelope<TransactionCoverageResponse>>(apiUrl("/coverage/transactions", { snapshot_id: sel.snapshot }));
  const jurisdictionCoverage = useApi<Envelope<CoverageJurisdictionsResponse>>(apiUrl("/coverage/jurisdictions", { snapshot_id: sel.snapshot }));
  const coverageSources = useApi<{ data: CoverageSourceEntry[]; notes: string[] }>(apiUrl("/coverage/sources"));
  const smallAreaTypes = useApi<Envelope<SmallAreaTypeInfo[]>>(apiUrl("/small-areas/types", { snapshot_id: sel.snapshot }));
  const parcelsStatus = useApi<Envelope<PropertyStatusResponse>>(apiUrl("/parcels/status", { snapshot_id: sel.snapshot }));
  const stateBounds = useApi<Boundaries>(apiUrl("/boundaries/state", { snapshot_id: sel.snapshot }));
  const stateMap = useApi<Envelope<MapData>>(
    apiUrl("/map/state", {
      metric: mapMetric,
      product: mapMetric.startsWith("acs_") ? "acs1" : null,
      ...sel.apiParams,
    }),
  );

  // Real backend probes for geographic universes (never fabricated)
  const countyCov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: "acs_median_home_value", geo_type: "county", snapshot_id: sel.snapshot }));
  const metroCov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: "acs_median_home_value", geo_type: "metro", snapshot_id: sel.snapshot }));
  const hmdaCountyCov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: "hmda_purchase_originations", geo_type: "county", snapshot_id: sel.snapshot }));
  const rentCountyCov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: "acs_median_gross_rent", geo_type: "county", snapshot_id: sel.snapshot }));
  const lausCountyCov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: "bls_unemployment_rate", geo_type: "county", snapshot_id: sel.snapshot }));
  const sdUnified = useApi<Envelope<GeographyHit[]>>(apiUrl("/geographies", { geo_type: "school_district_unified", limit: 1, snapshot_id: sel.snapshot }));
  const expansionProbe = useApi<Envelope<{ summary: { total_events: number; unique_metros: number; unique_counties: number } }>>(
    apiUrl("/intelligence/expansion/summary", { snapshot_id: sel.snapshot }),
  );

  const freshnessBySource = useMemo(() => {
    const m = new Map<string, FreshnessData["sources"][number]>();
    for (const s of freshness.data?.data.sources ?? []) m.set(s.source_id, s);
    return m;
  }, [freshness.data]);

  const accessBySource = useMemo(() => {
    const m = new Map<string, AccessClassification>();
    for (const s of NATIONWIDE_SOURCE_REGISTRY) m.set(s.sourceId, s.accessClass);
    return m;
  }, []);

  const stateMetricVal = useMemo(() => {
    const m = new Map<string, MapData["values"][number]>();
    for (const v of stateMap.data?.data.values ?? []) m.set(v.geo_id, v);
    return m;
  }, [stateMap.data]);

  // Build 51-jurisdiction (50 states + DC) + PR summary strictly from live state boundaries & map values
  const stateRows = useMemo(() => {
    const fromBounds = new Map((stateBounds.data?.features ?? []).map((f) => [f.properties.geo_id, f.properties.name]));
    const ids = Object.keys(US_STATE_NAMES).sort();
    const q = stateSearch.trim().toLowerCase();
    return ids
      .map((fips) => {
        const name = fromBounds.get(fips) ?? US_STATE_NAMES[fips];
        const v = stateMetricVal.get(fips);
        const status: CoverageStatusBadge = v && v.value !== null ? (v.reliability === "unreliable" ? "unreliable" : "available") : "missing";
        return { fips, name, value: v?.value ?? null, unit: v?.unit ?? null, period: v?.period_label ?? "—", reliability: v?.reliability ?? null, status };
      })
      .filter((r) => !q || r.name.toLowerCase().includes(q) || r.fips.includes(q));
  }, [stateBounds.data, stateMetricVal, stateSearch]);

  const allSeries = quality.data?.data.series ?? [];
  const allRegistry = coverageRegistry.data?.data ?? [];
  const smallTypeMap = useMemo(() => {
    const m = new Map<string, SmallAreaTypeInfo>();
    for (const t of smallAreaTypes.data?.data ?? []) m.set(t.geo_type, t);
    return m;
  }, [smallAreaTypes.data]);

  const regBest = (geoType: string, preferredMetric = "acs_median_home_value", preferredVintage?: string): CoverageRegistryRow | undefined => {
    const matches = allRegistry.filter(
      (r) => r.geo_type === geoType && (!preferredVintage || r.geo_vintage === preferredVintage),
    );
    return (
      matches.find((r) => r.metric_code === preferredMetric && r.product === "acs5") ??
      matches.find((r) => r.metric_code === preferredMetric) ??
      matches.find((r) => r.product === "acs5") ??
      matches[0]
    );
  };

  const filteredRegistry = useMemo(() => {
    const rq = regQuery.trim().toLowerCase();
    return allRegistry.filter((r) => {
      if (regGeoFilter && r.geo_type !== regGeoFilter) return false;
      if (regProductFilter && r.product !== regProductFilter) return false;
      if (regSourceFilter && r.source_id !== regSourceFilter) return false;
      if (regEvidenceFilter && r.evidence_level !== regEvidenceFilter) return false;
      if (rq) {
        const mName = metrics.name(r.metric_code).toLowerCase();
        if (!r.metric_code.toLowerCase().includes(rq) && !mName.includes(rq) && !r.geo_vintage.toLowerCase().includes(rq)) return false;
      }
      return true;
    });
  }, [allRegistry, regGeoFilter, regProductFilter, regSourceFilter, regEvidenceFilter, regQuery, metrics]);

  const txRowsAll = txCoverage.data?.data.counties ?? [];
  const txGroupOptions = useMemo(() => [...new Set(txRowsAll.map((r) => r.jurisdiction_group))].sort(), [txRowsAll]);
  const txHistoryOptions = useMemo(() => [...new Set(txRowsAll.map((r) => r.history))].sort(), [txRowsAll]);
  const filteredTxRows = useMemo(
    () =>
      txRowsAll.filter((r) => {
        if (txGroupFilter && r.jurisdiction_group !== txGroupFilter) return false;
        if (txHistoryFilter && r.history !== txHistoryFilter) return false;
        if (txEvidenceFilter && r.evidence_level !== txEvidenceFilter) return false;
        return true;
      }),
    [txRowsAll, txGroupFilter, txHistoryFilter, txEvidenceFilter],
  );

  const jurStatesAll = jurisdictionCoverage.data?.data.states ?? [];
  const jurStatusOptions = useMemo(() => [...new Set(jurStatesAll.map((s) => s.status))].sort(), [jurStatesAll]);
  const jurDisclosureOptions = useMemo(() => [...new Set(jurStatesAll.map((s) => s.disclosure))].sort(), [jurStatesAll]);
  const filteredJurisdictions = useMemo(
    () =>
      jurStatesAll.filter((s) => {
        if (jurStatusFilter && s.status !== jurStatusFilter) return false;
        if (jurDisclosureFilter && s.disclosure !== jurDisclosureFilter) return false;
        return true;
      }),
    [jurStatesAll, jurStatusFilter, jurDisclosureFilter],
  );

  const regGeoOptions = useMemo(() => [...new Set(allRegistry.map((r) => r.geo_type))].sort(), [allRegistry]);
  const regProductOptions = useMemo(() => [...new Set(allRegistry.map((r) => r.product))].sort(), [allRegistry]);
  const regSourceOptions = useMemo(() => [...new Set(allRegistry.map((r) => r.source_id))].sort(), [allRegistry]);
  const filteredSeries = useMemo(() => {
    const iq = indicatorQuery.trim().toLowerCase();
    return allSeries.filter((row) => {
      if (sourceFilter && row.source_id !== sourceFilter) return false;
      if (geoFilter && row.geo_type !== geoFilter) return false;
      if (periodFilter && !row.period_label.includes(periodFilter)) return false;
      if (reliabilityFilter && !row.states.includes(reliabilityFilter)) return false;
      if (freshnessFilter && freshnessBySource.get(row.source_id)?.status !== freshnessFilter) return false;
      if (accessFilter && (accessBySource.get(row.source_id) ?? "public_integrated") !== accessFilter) return false;
      if (iq) {
        const mName = metrics.name(row.metric_code).toLowerCase();
        if (!row.metric_code.toLowerCase().includes(iq) && !mName.includes(iq)) return false;
      }
      return true;
    });
  }, [allSeries, sourceFilter, geoFilter, periodFilter, reliabilityFilter, freshnessFilter, accessFilter, accessBySource, freshnessBySource, indicatorQuery, metrics]);

  // Releases arrive in release_id order (oldest first). Headline counts use the newest release of the
  // widest-coverage product, so ACS 1-year's 65k-population threshold is not reported as a coverage gap.
  const widest = (rs?: CoverageRelease[]) => {
    if (!rs?.length) return undefined;
    const top = rs.reduce((a, b) => (b.available >= a.available ? b : a));
    return rs.filter((r) => r.product === top.product).at(-1);
  };
  const countyLatest = widest(countyCov.data?.data.releases);
  const metroLatest = widest(metroCov.data?.data.releases);
  const hmdaLatest = widest(hmdaCountyCov.data?.data.releases);
  const rentLatest = widest(rentCountyCov.data?.data.releases);
  const lausLatest = widest(lausCountyCov.data?.data.releases);
  const listingMetricsCount = metrics.list.filter((m) => m.metric_code.startsWith("rdc_") && m.observations > 0).length;
  const statesWithVal = stateRows.filter((r) => r.fips !== "72" && r.status === "available").length;

  const zctaTypeInfo = smallTypeMap.get("zcta");
  const zctaReg = regBest("zcta", "acs_median_home_value", "census2020");
  const zipReg = regBest("zip", "fhfa_hpi_zip5_index");
  const zip3Reg = regBest("zip3", "fhfa_hpi_zip3_index");
  const tractTypeInfo = smallTypeMap.get("tract");
  const tract2020Reg = regBest("tract", "acs_median_home_value", "census2020");
  const tract2010Reg = regBest("tract", "acs_median_home_value", "census2010");
  const bgTypeInfo = smallTypeMap.get("block_group");
  const bg2020Reg = regBest("block_group", "acs_median_home_value", "census2020");
  const microTypeInfo = smallTypeMap.get("micro");
  const microReg = regBest("micro", "acs_median_home_value");
  const placeTypeInfo = smallTypeMap.get("place");
  const placeReg = regBest("place", "acs_median_home_value");
  const cousubTypeInfo = smallTypeMap.get("county_subdivision");
  const cousubReg = regBest("county_subdivision", "acs_median_home_value");
  const permitTypeInfo = smallTypeMap.get("permit_office");
  const permitReg = regBest("permit_office", "bps_units_total");
  const uadCountyReg = regBest("county", "uad_median_appraised_value");
  const propSalesReg = regBest("county", "property_recorded_sales");
  const propParcelReg = regBest("county", "property_residential_parcels");
  const integratedJurisdictions = parcelsStatus.data?.data.jurisdictions ?? [];

  const smallAreaNotBuilt = smallAreaTypes.error?.status === 409;

  const domainCards: {
    domain: string;
    status: CoverageStatusBadge;
    coverageText: string;
    detail: string;
    href: string;
  }[] = [
    {
      domain: "50 States + D.C.",
      status: statesWithVal > 0 ? "available" : "missing",
      coverageText: stateMap.data ? `${statesWithVal} / 51 jurisdictions` : "Loading…",
      detail: `Measured on ${metrics.name(mapMetric)}.`,
      href: "/map/?map_geo=state",
    },
    {
      domain: "Counties",
      status: countyLatest && countyLatest.available > 0 ? "available" : "missing",
      coverageText: countyCov.data ? `${(countyLatest?.available ?? 0).toLocaleString()} / ${countyCov.data.data.known_geographies.toLocaleString()} known (${countyLatest?.release_id ?? "n/a"})` : "Loading…",
      detail: lausLatest ? `ACS/PEP/IRS/BPS nationwide; UAD ${uadCountyReg ? `${uadCountyReg.latest_with_value.toLocaleString()} counties` : "n/a"}; LAUS sample ${lausLatest.available}.` : "ACS/PEP/IRS/BPS nationwide.",
      href: "/map/?map_geo=county",
    },
    {
      domain: "Metropolitan Areas",
      status: metroLatest && metroLatest.available > 0 ? "available" : "missing",
      coverageText: metroCov.data ? `${(metroLatest?.available ?? 0).toLocaleString()} / ${metroCov.data.data.known_geographies.toLocaleString()} OMB CBSAs` : "Loading…",
      detail: "OMB 2023 delineation; 2020 segments kept un-spliced.",
      href: "/map/?map_geo=metro",
    },
    {
      domain: "Census & Metro Divisions",
      status: "available",
      coverageText: "9 Census divisions · 37 Metro divisions",
      detail: "FHFA HPI across 9 Census divisions & 37 metro divisions; FHFA NMDB across 9 Census divisions & 33 metro divisions.",
      href: "/rankings/?rank_geo=census_division&metric=nmdb_outstanding_mortgages",
    },
    {
      domain: "Micropolitan Areas",
      status: smallAreaNotBuilt ? "unsupported_level" : microTypeInfo ? "available" : "missing",
      coverageText: smallAreaNotBuilt
        ? "Not built in this snapshot"
        : microReg
          ? `${microReg.latest_with_value.toLocaleString()} / ${microReg.universe.toLocaleString()} (${microReg.geo_vintage})`
          : microTypeInfo
            ? `${(microTypeInfo.vintages.find((v) => v.geo_vintage === "cbsa2023")?.geographies ?? 0).toLocaleString()} areas`
            : "Loading…",
      detail: microTypeInfo
        ? `${microTypeInfo.metrics.length} indicators · universe vs latest ACS5 with value shown separately.`
        : "Served via /api/v1/small-areas (transform v6+).",
      href: "/tracts/?small_type=micro",
    },
    {
      domain: "ZCTAs (ZIP Approx.)",
      status: smallAreaNotBuilt ? "unsupported_level" : zctaTypeInfo ? "available" : "missing",
      coverageText: smallAreaNotBuilt
        ? "Not built in this snapshot"
        : zctaReg
          ? `${zctaReg.latest_with_value.toLocaleString()} / ${zctaReg.universe.toLocaleString()} (2020 ZCTAs)`
          : zctaTypeInfo
            ? `${(zctaTypeInfo.vintages.find((v) => v.geo_vintage === "census2020")?.geographies ?? 0).toLocaleString()} ZCTAs (census2020)`
            : "Loading…",
      detail: zctaTypeInfo
        ? `${zctaTypeInfo.metrics.length} ACS 5-yr metrics across 2020 & 2010 vintages; distinct from USPS ZIP5.`
        : "Pending snapshot rebuild.",
      href: "/zcta/",
    },
    {
      domain: "USPS ZIP5 & ZIP3 (FHFA)",
      status: smallAreaNotBuilt ? "unsupported_level" : zipReg || zip3Reg ? "available" : "missing",
      coverageText: smallAreaNotBuilt
        ? "Not built in this snapshot"
        : zipReg
          ? `${zipReg.latest_with_value.toLocaleString()} ZIP5 · ${zip3Reg?.latest_with_value.toLocaleString() ?? "0"} ZIP3`
          : "Loading…",
      detail: "FHFA House Price Index only (index_not_price); never joined with Census ZCTAs.",
      href: "/zcta/?small_type=zip",
    },
    {
      domain: "2020 & 2010 Census Tracts",
      status: smallAreaNotBuilt ? "unsupported_level" : tractTypeInfo ? "available" : "missing",
      coverageText: smallAreaNotBuilt
        ? "Not built in this snapshot"
        : tract2020Reg
          ? `2020: ${tract2020Reg.latest_with_value.toLocaleString()}/${tract2020Reg.universe.toLocaleString()} · 2010: ${(tract2010Reg?.geographies ?? 0).toLocaleString()}`
          : "Loading…",
      detail: tractTypeInfo
        ? `${tractTypeInfo.metrics.length} indicators (ACS5, FHFA HPI, FHFA UAD); 2010 vs 2020 never spliced.`
        : "Scoped tract lookup via /api/v1/small-areas.",
      href: "/tracts/",
    },
    {
      domain: "Census Block Groups",
      status: smallAreaNotBuilt ? "unsupported_level" : bgTypeInfo ? "available" : "missing",
      coverageText: smallAreaNotBuilt
        ? "Not built in this snapshot"
        : bg2020Reg
          ? `2020: ${bg2020Reg.latest_with_value.toLocaleString()}/${bg2020Reg.universe.toLocaleString()} (${bg2020Reg.latest_unreliable.toLocaleString()} CV>30%)`
          : "Loading…",
      detail: "ACS 5-year only; high sampling variance flagged separately from availability.",
      href: "/tracts/?small_type=block_group",
    },
    {
      domain: "Places & Towns (MCDs)",
      status: smallAreaNotBuilt ? "unsupported_level" : placeTypeInfo || cousubTypeInfo ? "available" : "missing",
      coverageText: smallAreaNotBuilt
        ? "Not built in this snapshot"
        : `${placeReg ? `${placeReg.latest_with_value.toLocaleString()} places` : "0 places"} · ${cousubReg ? `${cousubReg.latest_with_value.toLocaleString()} MCDs` : "0 MCDs"}`,
      detail: "Incorporated places & CDPs (state-nested) + County subdivisions (ACS5).",
      href: "/tracts/?small_type=place",
    },
    {
      domain: "Permit Offices (BPS)",
      status: smallAreaNotBuilt ? "unsupported_level" : permitTypeInfo ? "available" : "missing",
      coverageText: smallAreaNotBuilt
        ? "Not built in this snapshot"
        : permitReg
          ? `${permitReg.geographies.toLocaleString()} / ${permitReg.universe.toLocaleString()} offices`
          : "Loading…",
      detail: "Annual units authorized (single-family, 5+ units); permits_not_completions + includes_imputation.",
      href: "/tracts/?small_type=permit_office",
    },
    {
      domain: "Parcels & Deed Transactions",
      status: integratedJurisdictions.length > 0 ? "available" : "restricted",
      coverageText:
        txCoverage.data?.data.summary
          ? `${txCoverage.data.data.summary.counties} / ${txCoverage.data.data.summary.county_universe.toLocaleString()} counties (${integratedJurisdictions.length} groups)`
          : integratedJurisdictions.length > 0
            ? `${integratedJurisdictions.length} jurisdictions (${(propParcelReg?.latest_with_value ?? 0).toLocaleString()} counties)`
            : hmdaCountyCov.data
              ? `0 parcels/deeds · ${(hmdaLatest?.available ?? 0).toLocaleString()} HMDA counties`
              : "0 parcels/deeds",
      detail:
        integratedJurisdictions.length > 0
          ? `${integratedJurisdictions.length} approved jurisdictions aggregate-only (serve_records=false); full vs latest-sale-only history kept separate.`
          : "Parcels/deeds gated (N2/N3, 404/409). HMDA purchase loans, FHFA HPI & UAD appraisals are live.",
      href: "/transactions/",
    },
    {
      domain: "Rental Market & Listings",
      status: listingMetricsCount > 0 ? "available" : rentLatest && rentLatest.available > 0 ? "available" : "restricted",
      coverageText: rentCountyCov.data ? `${(rentLatest?.available ?? 0).toLocaleString()} counties (ACS gross/contract rent)` : "Loading…",
      detail: "ACS rent live nationwide; HUD_API_TOKEN enables HUD FMR/IL; Realtor.com (D18) & Redfin stay gated.",
      href: "/rentals/",
    },
    {
      domain: "Historical Vintages",
      status: "awaiting_credentials",
      coverageText: "FHFA retrospective; ALFRED pending",
      detail: "Own archive accruing from 2026-12; ALFRED requires FRED_API_KEY.",
      href: "/history/",
    },
    {
      domain: "Educational / Districts",
      status: sdUnified.data?.page?.total ? "available" : "missing",
      coverageText: sdUnified.data?.page ? `${sdUnified.data.page.total.toLocaleString()} unified districts (ACS)` : "Loading…",
      detail: "Resident ACS profiles live; NCES CCD/EDGE pending D1; outcomes excluded (D3).",
      href: "/school-districts/",
    },
    {
      domain: "Corporate Expansion",
      status: expansionProbe.error?.status === 403 ? "restricted" : expansionProbe.data ? "available" : "missing",
      coverageText:
        expansionProbe.error?.status === 403
          ? "Research gate (RE_RESEARCH_PREVIEW=1)"
          : expansionProbe.data
            ? `${expansionProbe.data.data.summary.total_events} draft events`
            : "Checking…",
      detail: "Draft register gated behind Owner Decisions D1–D5.",
      href: "/expansion/",
    },
  ];

  const sourceOptions = useMemo(() => [...new Set(allSeries.map((s) => s.source_id))].sort(), [allSeries]);
  const geoOptions = useMemo(() => [...new Set(allSeries.map((s) => s.geo_type))].sort(), [allSeries]);

  const seriesStatusOf = (row: QualitySeriesRow): CoverageStatusBadge => {
    const acc = accessBySource.get(row.source_id);
    if (acc === "gated_owner_decision" || acc === "non_commercial_only" || acc === "commercial_license_required") return "restricted";
    if (row.states.includes("unavailable")) return "missing";
    if (row.states.includes("stale")) return "stale";
    if (row.states.includes("unreliable")) return "unreliable";
    if (acc === "public_key_needed" && row.geo_type === "county" && row.source_id === "bls_laus" && row.with_value < 50) return "awaiting_credentials";
    return "available";
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Nationwide Data Coverage Command Center</h1>
          <p className="text-xs text-ink-2">
            Live geographic, source, freshness, reliability, and licensing coverage across all 50 states, D.C., and sub-national layers.
          </p>
        </div>
        <div className="flex flex-wrap gap-2 text-xs">
          <Link href={sel.href("/data/")} className="btn-terminal">
            Data Operations &amp; Credentials
          </Link>
          <button
            type="button"
            className="btn-terminal border-accent bg-accent-soft font-semibold"
            disabled={filteredSeries.length === 0}
            onClick={() => {
              const csv = buildCsv(
                ["metric_code", "metric_name", "geo_type", "source_id", "product", "period_label", "published_rows", "with_value", "unreliable", "states", "freshness"],
                filteredSeries.map((r) => [
                  r.metric_code,
                  metrics.name(r.metric_code),
                  r.geo_type,
                  r.source_id,
                  r.product,
                  r.period_label,
                  r.published_rows,
                  r.with_value,
                  r.unreliable,
                  r.states.join(";"),
                  freshnessBySource.get(r.source_id)?.status ?? "",
                ]),
                {
                  snapshotId: quality.data?.snapshot_id ?? sel.snapshot,
                  asOf: sel.asOf ? `UNFILTERED_SNAPSHOT (requested as_of=${sel.asOf})` : null,
                  disclaimer: "live_backend_coverage_command_center",
                },
              );
              downloadCsv(`nationwide-coverage-${filteredSeries.length}series.csv`, csv);
            }}
          >
            Export Coverage CSV ({filteredSeries.length})
          </button>
        </div>
      </div>

      <Notice kind="info" title="Separated coverage dimensions (never combined into one score)">
        Live counts below come directly from <code>/api/v1/coverage/registry</code>, <code>/api/v1/coverage/sources</code>,{" "}
        <code>/api/v1/small-areas/types</code>, and <code>/api/v1/data/quality</code>. Geographic universe counts, indicator availability,
        statistical reliability (CV &gt; 30%), and usage/licensing tier (Category A–E) are kept strictly separate.
      </Notice>

      {sel.asOf && (
        <Notice kind="warning" title={`Historical as-of limit active (${sel.asOf}) — Coverage Scope`}>
          The state choropleth map applies <code>as_of={sel.asOf}</code>, whereas <code>/api/v1/coverage/registry</code>,{" "}
          <code>/api/v1/data/quality</code>, <code>/api/v1/data/freshness</code>, <code>/api/v1/small-areas/types</code>, and{" "}
          <code>/api/v1/parcels/status</code> summarize the full snapshot universe without <code>available_from</code> filtering.
        </Notice>
      )}

      {/* Domain Nationwide Coverage Grid */}
      <section aria-label="Domain coverage matrix" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {domainCards.map((c) => (
          <Link key={c.domain} href={sel.href(c.href)} className="kpi-tile block hover:border-accent transition-colors">
            <div className="flex items-start justify-between gap-2">
              <p className="kpi-label">{c.domain}</p>
              <StatusChip status={c.status} />
            </div>
            <p className="mt-1.5 text-base font-semibold tabular text-ink">{c.coverageText}</p>
            <p className="mt-1 text-[11px] text-ink-2">{c.detail}</p>
          </Link>
        ))}
      </section>

      <CoverageDiagnostics snapshot={sel.snapshot} />

      {/* Part D: Acquisition Availability vs. Integrated Snapshot Availability Breakdown */}
      <section className="panel overflow-hidden" aria-label="Acquisition availability vs integrated data separation">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Property Acquisition Readiness vs. Integrated Snapshot Coverage</h2>
            <p className="text-[11px] text-ink-2">
              Strictly separates researched public sources from data actually integrated in the active snapshot (discovery ≠ integration).
            </p>
          </div>
          <Link href={sel.href("/parcels/")} className="text-xs text-accent underline">
            Inspect Parcel &amp; Cleaning Funnel →
          </Link>
        </div>
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Coverage Dimension</th>
                <th scope="col">Integrated Snapshot Availability</th>
                <th scope="col">Verified Acquisition Availability (Research Registry)</th>
                <th scope="col">Key Guardrail / Distinction</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className="font-medium">1. Statewide Parcel &amp; Roll Coverage</td>
                <td className="text-xs">
                  {integratedJurisdictions.length > 0
                    ? `${integratedJurisdictions.length} public groups (${txCoverage.data?.data.summary.counties ?? 0} counties/regions in snapshot)`
                    : "Not ingested in active snapshot"}
                </td>
                <td className="text-xs text-ink-2">51-jurisdiction registry in `/coverage/jurisdictions` (FL, IL, MD, NJ, MA, CT, DC, Cook, Allegheny, King, MN, NYC live)</td>
                <td className="text-xs text-ink-2">Assessor rolls stay aggregate-only (403 on row search); latest-sale-only rolls marked `latest_sale_records`.</td>
              </tr>
              <tr>
                <td className="font-medium">2. County-Specific Parcel Coverage</td>
                <td className="text-xs">
                  {propParcelReg
                    ? `${propParcelReg.latest_with_value.toLocaleString()} counties (${propParcelReg.observations_with_value.toLocaleString()} obs)`
                    : "Parcel rolls inactive in this snapshot"}
                </td>
                <td className="text-xs text-ink-2">Integrated county rolls (DC, FL, MD, NJ, NYC, Cook, Allegheny, King, MA, MN); CT OPM has no parcel roll</td>
                <td className="text-xs text-ink-2">Owner PII stripped prior to ingestion; no nationwide bulk commercial dump.</td>
              </tr>
              <tr>
                <td className="font-medium">3. Actual Recorded Transactions</td>
                <td className="text-xs">
                  {txCoverage.data?.data.counties
                    ? `${txCoverage.data.data.counties.filter((c) => c.evidence_level !== "latest_sale_records").length} deed-record counties + ${txCoverage.data.data.counties.filter((c) => c.evidence_level === "latest_sale_records").length} latest-sale counties`
                    : propSalesReg
                      ? `${propSalesReg.latest_with_value.toLocaleString()} counties`
                      : "0 deed sale counties in active snapshot"}
                </td>
                <td className="text-xs text-ink-2">Full 50-state + D.C. disclosure, access, commercial terms &amp; licensing checks below</td>
                <td className="text-xs text-ink-2">Requires &gt;= 30 single-parcel non-nominal sales before median/quartiles publish.</td>
              </tr>
              <tr>
                <td className="font-medium">4. Property Assessments</td>
                <td className="text-xs">
                  {integratedJurisdictions.length > 0
                    ? `${integratedJurisdictions.map((j) => j.group).join(", ")} roll medians`
                    : "0 assessment rolls ingested (ACS owner values & UAD appraisals separate)"}
                </td>
                <td className="text-xs text-ink-2">Widely available across state/county GIS (incl. non-disclosure states)</td>
                <td className="text-xs text-ink-2">Assessed values, UAD appraisals &amp; NMDB values are NEVER substituted for recorded sale prices.</td>
              </tr>
              <tr>
                <td className="font-medium">5. Historical Sales Depth</td>
                <td className="text-xs">
                  {txCoverage.data?.data.summary.by_history
                    ? Object.entries(txCoverage.data.data.summary.by_history)
                        .map(([k, v]) => `${HISTORY_MODE_LABEL[k] ?? k}: ${v}`)
                        .join(" · ")
                    : "HMDA 2018+ & FHFA HPI 1975+"}
                </td>
                <td className="text-xs text-ink-2">Full (`dc`, `nyc`, `cook`, `il`, `allegheny`, `ct`), Rolling (`king`), Latest-sale/roll-yr (`fl`, `md`, `nj`, `ma`, `mn`)</td>
                <td className="text-xs text-ink-2">Latest-sale-only rolls (`latest_sale_records`) publish only latest covered year, never multi-year history.</td>
              </tr>
              <tr>
                <td className="font-medium">6. Current Housing Listings / DOM</td>
                <td className="text-xs font-semibold text-warn">{listingMetricsCount} / 7 active listing series</td>
                <td className="text-xs text-ink-2">Realtor (Decision 18), Redfin (Non-Commercial D), Zillow (Terms 403); zero free government MLS inventory</td>
                <td className="text-xs text-ink-2">Gated without license/approval; Census HVS vacancy &amp; NRS supply shown instead.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      {/* 50 States + D.C. Interactive Coverage Map & Table */}
      <section className="panel overflow-hidden" aria-label="50 states and DC coverage map">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">50 States &amp; District of Columbia Coverage Map</h2>
            <p className="text-[11px] text-ink-2">
              Inspecting live state values for <strong>{metrics.name(mapMetric)}</strong> ({statesWithVal}/51 states + D.C. published).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <label className="flex items-center gap-1.5">
              <span className="text-ink-2">Indicator:</span>
              <select className="control-input py-1" value={mapMetric} onChange={(e) => setMapMetric(e.target.value)}>
                <option value="acs_median_home_value">Median home value (ACS)</option>
                <option value="acs_median_gross_rent">Median gross rent (ACS B25064)</option>
                <option value="hmda_purchase_originations">HMDA purchase originations</option>
                <option value="fhfa_hpi_po_sa">FHFA HPI (PO SA)</option>
                <option value="irs_net_migration_rate_filer">IRS net filer migration</option>
                <option value="qcew_employment">BLS QCEW employment</option>
                <option value="bls_unemployment_rate">BLS LAUS unemployment</option>
              </select>
            </label>
          </div>
        </div>
        <div className="grid gap-4 p-3 lg:grid-cols-[1.25fr_1fr]">
          <div>
            {stateBounds.data && stateMap.data ? (
              <MarketMap
                boundaries={stateBounds.data}
                data={stateMap.data.data}
                selectedId={selectedState}
                onSelect={(id) => setSelectedState(id)}
                label="50 States and D.C. data coverage"
              />
            ) : (
              <p className="p-4 text-xs text-ink-2">
                {stateBounds.error || stateMap.error
                  ? "State coverage map unavailable (check API connection)."
                  : "Loading state boundaries and coverage values…"}
              </p>
            )}
          </div>
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <input
                type="search"
                className="control-input w-full py-1 text-xs"
                placeholder="Filter 50 states + D.C. + PR by name or FIPS…"
                aria-label="Filter states"
                value={stateSearch}
                onChange={(e) => setStateSearch(e.target.value)}
              />
            </div>
            <div className="rounded border border-line">
              <VirtualTable
                rows={stateRows}
                rowKey={(r) => r.fips}
                maxHeight={360}
                virtualizeThreshold={60}
                caption="50 states and District of Columbia live indicator coverage"
                columns={[
                  {
                    key: "state",
                    header: "Jurisdiction",
                    render: (r) => (
                      <Link href={sel.href("/explore/", { geo: `state:${r.fips}` })} className="text-accent hover:underline font-medium">
                        {r.name} <span className="font-mono text-[10px] text-ink-2">({r.fips})</span>
                      </Link>
                    ),
                  },
                  {
                    key: "status",
                    header: "Status",
                    render: (r) => <StatusChip status={r.status} />,
                  },
                  {
                    key: "val",
                    header: "Value",
                    className: "num",
                    render: (r) => (r.value !== null ? formatValue(r.value, r.unit) : "Unavailable"),
                  },
                  {
                    key: "period",
                    header: "Period",
                    render: (r) => <span className="text-ink-2">{r.period}</span>,
                  },
                ]}
              />
            </div>
          </div>
        </div>
      </section>

      {/* Geographic Hierarchy Support Matrix */}
      <section className="panel overflow-hidden" aria-label="Geographic hierarchy support">
        <div className="panel-header">
          <h2 className="panel-title">Nationwide Geographic Hierarchy &amp; Level Readiness</h2>
          <span className="text-xs text-ink-2">{GEO_HIERARCHY_LEVELS.length} canonical levels tracked</span>
        </div>
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Geographic Level</th>
                <th scope="col">Backend Status</th>
                <th scope="col">Identifier Format</th>
                <th scope="col">Nesting &amp; Vintage Rules</th>
                <th scope="col">Workflow</th>
              </tr>
            </thead>
            <tbody>
              {GEO_HIERARCHY_LEVELS.map((lvl) => (
                <tr key={lvl.type}>
                  <td className="font-medium">{lvl.label}</td>
                  <td>
                    <StatusChip
                      status={
                        lvl.backendSupportedToday
                          ? "available"
                          : lvl.type === "attendance_zone" || lvl.type === "parcel"
                            ? "restricted"
                            : "unsupported_level"
                      }
                    />
                  </td>
                  <td className="font-mono text-xs text-ink-2">{lvl.idFormat}</td>
                  <td className="text-xs text-ink-2">{lvl.nestingNote}</td>
                  <td>
                    <Link href={sel.href(lvl.routeHref)} className="text-xs text-accent underline">
                      Open →
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Actual Recorded-Sale Transaction Coverage (/api/v1/coverage/transactions) */}
      <section className="panel overflow-hidden" aria-label="Recorded sale transaction-level coverage">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Transaction-Level Recorded Sales Coverage (<code>/api/v1/coverage/transactions</code>)</h2>
            <p className="text-[11px] text-ink-2">
              Separated strictly from nationwide aggregate coverage (HMDA loans, FHFA indexes, NMDB, CFPB, ACS). Latest-sale-only rolls cover only the latest year, not multi-year histories.
            </p>
          </div>
          {txCoverage.data && (
            <button
              type="button"
              className="btn-terminal py-1 text-xs"
              disabled={filteredTxRows.length === 0}
              onClick={() => {
                const csv = buildCsv(
                  [
                    "county_fips",
                    "state_fips",
                    "jurisdiction_group",
                    "evidence_level",
                    "history",
                    "first_year",
                    "last_year",
                    "years_published",
                    "latest_year_sales",
                    "tract_statistics",
                    "population",
                    "housing_units",
                    "hmda_purchase_originations",
                  ],
                  filteredTxRows.map((r) => [
                    r.county_fips,
                    r.state_fips,
                    r.jurisdiction_group,
                    r.evidence_level ?? "",
                    r.history,
                    r.first_year,
                    r.last_year,
                    r.years_published,
                    r.latest_year_sales,
                    r.tract_statistics,
                    r.population ?? null,
                    r.housing_units ?? null,
                    r.hmda_purchase_originations ?? null,
                  ]),
                  {
                    snapshotId: txCoverage.data?.snapshot_id ?? sel.snapshot,
                    asOf: sel.asOf ? `UNFILTERED_SNAPSHOT (requested as_of=${sel.asOf})` : null,
                    disclaimer: "transaction_level_coverage_separate_from_aggregates",
                  },
                );
                downloadCsv(`transaction-coverage-${filteredTxRows.length}.csv`, csv);
              }}
            >
              Export Tx Coverage CSV ({filteredTxRows.length})
            </button>
          )}
        </div>
        <Async state={txCoverage} empty="Transaction coverage table not built in this snapshot (requires transform v11+).">
          {(env) => (
            <div className="space-y-3">
              {env.data.summary.denominators && env.data.summary.coverage && (
                <div className="grid gap-3 border-b border-line p-3 sm:grid-cols-2 lg:grid-cols-4">
                  {(() => {
                    const cAll = env.data.summary.counties;
                    const cUniv = env.data.summary.county_universe;
                    const cDeed = env.data.counties.filter((r) => r.evidence_level !== "latest_sale_records").length;
                    const cLast = env.data.counties.filter((r) => r.evidence_level === "latest_sale_records").length;
                    return (
                      <div className="rounded border border-line bg-surface-2 p-2.5 text-xs space-y-1">
                        <div className="flex items-baseline justify-between gap-1">
                          <span className="font-semibold text-ink">Aligned U.S. Counties (50+DC)</span>
                        </div>
                        <p className="text-base font-semibold tabular text-ink">
                          {cUniv > 0 ? `${((100 * cAll) / cUniv).toFixed(1)}%` : "—"}{" "}
                          <span className="text-[11px] font-normal text-ink-2">
                            ({cAll.toLocaleString()} / {cUniv.toLocaleString()})
                          </span>
                        </p>
                        <div className="text-[11px] text-ink-2 tabular space-y-0.5">
                          <div>
                            Deed records (<code>transaction_records</code>):{" "}
                            <strong className="text-good">{cUniv > 0 ? `${((100 * cDeed) / cUniv).toFixed(1)}%` : cDeed}</strong> ({cDeed})
                          </div>
                          <div>
                            Latest-sale rolls (<code>latest_sale_records</code>):{" "}
                            <strong className="text-warn">{cUniv > 0 ? `${((100 * cLast) / cUniv).toFixed(1)}%` : cLast}</strong> ({cLast})
                          </div>
                        </div>
                      </div>
                    );
                  })()}
                  {(
                    [
                      ["population", "Resident Population (PEP)", false],
                      ["housing_units", "Housing Inventory (ACS 5-Yr Units)", false],
                      ["hmda_purchase_originations", "Purchase Loans (HMDA Proxy — excl. cash)", true],
                    ] as const
                  ).map(([key, title, isProxy]) => {
                    const den = env.data.summary.denominators?.[key];
                    const cov = env.data.summary.coverage?.[key];
                    if (!cov) return null;
                    return (
                      <div key={key} className="rounded border border-line bg-surface-2 p-2.5 text-xs space-y-1">
                        <div className="flex items-baseline justify-between gap-1">
                          <span className="font-semibold text-ink">{title}</span>
                          {isProxy && (
                            <span className="rounded border border-warn/40 bg-warn-soft px-1 text-[10px] text-warn">Proxy</span>
                          )}
                        </div>
                        <p className="text-base font-semibold tabular text-ink">
                          {(cov.all.share * 100).toFixed(1)}%{" "}
                          <span className="text-[11px] font-normal text-ink-2">
                            ({Math.round(cov.all.covered).toLocaleString()} / {Math.round(den?.total ?? 0).toLocaleString()})
                          </span>
                        </p>
                        <div className="text-[11px] text-ink-2 tabular space-y-0.5">
                          <div>
                            Deed records (<code>transaction_records</code>):{" "}
                            <strong className="text-good">
                              {((cov.transaction_records?.share ?? 0) * 100).toFixed(1)}%
                            </strong>
                          </div>
                          <div>
                            Latest-sale rolls (<code>latest_sale_records</code>):{" "}
                            <strong className="text-warn">
                              {((cov.latest_sale_records?.share ?? 0) * 100).toFixed(1)}%
                            </strong>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-2 px-3 py-2 text-xs">
                <div className="flex flex-wrap gap-3 tabular">
                  <span>
                    <strong className="text-ink">{env.data.summary.counties}</strong> / {env.data.summary.county_universe.toLocaleString()} counties
                    {env.data.summary.county_share !== null && ` (${(env.data.summary.county_share * 100).toFixed(1)}%)`}
                  </span>
                  <span>
                    <strong className="text-ink">{env.data.summary.states}</strong> states/D.C.
                  </span>
                  {Object.entries(env.data.summary.by_history).map(([h, cnt]) => (
                    <span key={h} className="rounded border border-line bg-surface px-1.5 py-0.5 text-[11px]">
                      {HISTORY_MODE_LABEL[h] ?? h}: <strong>{cnt}</strong>
                    </span>
                  ))}
                </div>
                <div className="flex flex-wrap gap-2">
                  <select
                    aria-label="Filter transaction jurisdiction group"
                    className="control-input py-1 text-xs"
                    value={txGroupFilter}
                    onChange={(e) => setTxGroupFilter(e.target.value)}
                  >
                    <option value="">All jurisdiction groups ({txGroupOptions.length})</option>
                    {txGroupOptions.map((g) => (
                      <option key={g} value={g}>
                        {g}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter transaction history mode"
                    className="control-input py-1 text-xs"
                    value={txHistoryFilter}
                    onChange={(e) => setTxHistoryFilter(e.target.value)}
                  >
                    <option value="">All history modes ({txHistoryOptions.length})</option>
                    {txHistoryOptions.map((h) => (
                      <option key={h} value={h}>
                        {HISTORY_MODE_LABEL[h] ?? h}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter transaction evidence level"
                    className="control-input py-1 text-xs"
                    value={txEvidenceFilter}
                    onChange={(e) => setTxEvidenceFilter(e.target.value)}
                  >
                    <option value="">All evidence levels</option>
                    <option value="transaction_records">Transaction Records (Deeds)</option>
                    <option value="latest_sale_records">Latest-Sale-Only Rolls</option>
                  </select>
                </div>
              </div>
              <VirtualTable
                rows={filteredTxRows}
                rowKey={(r) => `${r.county_fips}-${r.jurisdiction_group}`}
                maxHeight={340}
                virtualizeThreshold={50}
                caption="Counties with transaction-level recorded sale statistics, separated from aggregate coverage"
                columns={[
                  {
                    key: "county",
                    header: "County / Region",
                    render: (r) => (
                      <span className="font-mono text-xs">
                        {r.county_fips} <span className="text-ink-2">({US_STATE_NAMES[r.state_fips] ?? r.state_fips})</span>
                      </span>
                    ),
                  },
                  {
                    key: "group",
                    header: "Jurisdiction",
                    render: (r) => <span className="font-mono text-xs">{r.jurisdiction_group}</span>,
                  },
                  {
                    key: "history",
                    header: "Evidence & History",
                    render: (r) => (
                      <div className="flex flex-wrap gap-1">
                        <span
                          className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${
                            r.evidence_level === "latest_sale_records" || r.history !== "full"
                              ? "border-warn/50 bg-warn-soft text-warn"
                              : "border-good/50 bg-good-soft text-good"
                          }`}
                        >
                          {HISTORY_MODE_LABEL[r.history] ?? r.history}
                        </span>
                        {r.evidence_level && (
                          <span className="rounded border border-line bg-surface-2 px-1 py-0.5 font-mono text-[10px] text-ink-2">
                            {r.evidence_level}
                          </span>
                        )}
                      </div>
                    ),
                  },
                  {
                    key: "years",
                    header: "Years Covered",
                    className: "num",
                    render: (r) => (
                      <span className="tabular text-xs">
                        {r.first_year ?? "—"}–{r.last_year ?? "—"} ({r.years_published} yr)
                      </span>
                    ),
                  },
                  {
                    key: "sales",
                    header: "Latest Yr Sales / Loans",
                    className: "num",
                    render: (r) => (
                      <span className="tabular text-xs">
                        {r.latest_year_sales !== null ? r.latest_year_sales.toLocaleString() : "—"}
                        {r.hmda_purchase_originations !== undefined && r.hmda_purchase_originations !== null && (
                          <span className="block text-[10px] text-ink-2">HMDA loans: {r.hmda_purchase_originations.toLocaleString()}</span>
                        )}
                      </span>
                    ),
                  },
                  {
                    key: "pop",
                    header: "Pop & Units",
                    className: "num",
                    render: (r) => (
                      <span className="tabular text-xs text-ink-2">
                        {r.population != null ? `${Math.round(r.population).toLocaleString()} pop` : "—"}
                        {r.housing_units != null && <span className="block text-[10px]">{Math.round(r.housing_units).toLocaleString()} units</span>}
                      </span>
                    ),
                  },
                ]}
              />
              <div className="px-3 pb-3">
                <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            </div>
          )}
        </Async>
      </section>

      {/* 50-State + D.C. Property Jurisdiction & Licensing Registry (/api/v1/coverage/jurisdictions) */}
      <section className="panel overflow-hidden" aria-label="50 state and DC property jurisdiction registry">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">50-State &amp; D.C. Property Disclosure &amp; Licensing Registry (<code>/api/v1/coverage/jurisdictions</code>)</h2>
            <p className="text-[11px] text-ink-2">
              Checked licensing terms, statutory price-disclosure classification, source history depth, update cadence, and snapshot-measured coverage per state.
            </p>
          </div>
          {jurisdictionCoverage.data && (
            <button
              type="button"
              className="btn-terminal py-1 text-xs"
              disabled={filteredJurisdictions.length === 0}
              onClick={() => {
                const csv = buildCsv(
                  ["state_fips", "name", "disclosure", "disclosure_basis", "status", "measured_counties", "measured_pop_share", "sources", "next_action"],
                  filteredJurisdictions.map((s) => [
                    s.state_fips,
                    s.name,
                    s.disclosure,
                    s.disclosure_basis,
                    s.status,
                    s.measured?.counties ?? 0,
                    s.measured?.population_share ?? null,
                    s.sources.map((src) => `${src.source_id ?? src.name ?? "?"}:${src.access ?? "?"}`).join("; "),
                    s.next_action ?? "",
                  ]),
                  { snapshotId: jurisdictionCoverage.data?.snapshot_id ?? sel.snapshot, disclaimer: "50_state_jurisdiction_licensing_registry" },
                );
                downloadCsv(`jurisdiction-registry-${filteredJurisdictions.length}.csv`, csv);
              }}
            >
              Export States CSV ({filteredJurisdictions.length})
            </button>
          )}
        </div>
        <Async state={jurisdictionCoverage} empty="Jurisdiction registry unavailable (requires transform v12+).">
          {(env) => (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-2 px-3 py-2 text-xs">
                <div className="flex flex-wrap gap-2">
                  {Object.entries(env.data.summary.status).map(([st, cnt]) => (
                    <span key={st} className="rounded border border-line bg-surface px-1.5 py-0.5 text-[11px] tabular">
                      {JURISDICTION_STATUS_LABEL[st] ?? st}: <strong>{cnt}</strong>
                    </span>
                  ))}
                </div>
                <div className="flex flex-wrap gap-2">
                  <select
                    aria-label="Filter jurisdiction status"
                    className="control-input py-1 text-xs"
                    value={jurStatusFilter}
                    onChange={(e) => setJurStatusFilter(e.target.value)}
                  >
                    <option value="">All statuses ({jurStatusOptions.length})</option>
                    {jurStatusOptions.map((st) => (
                      <option key={st} value={st}>
                        {JURISDICTION_STATUS_LABEL[st] ?? st}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter price disclosure status"
                    className="control-input py-1 text-xs"
                    value={jurDisclosureFilter}
                    onChange={(e) => setJurDisclosureFilter(e.target.value)}
                  >
                    <option value="">All disclosure classes</option>
                    {jurDisclosureOptions.map((d) => (
                      <option key={d} value={d}>
                        {d.replaceAll("_", " ")}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <VirtualTable
                rows={filteredJurisdictions}
                rowKey={(s) => s.state_fips}
                maxHeight={420}
                virtualizeThreshold={55}
                caption="50 states and District of Columbia property sale disclosure, source licensing, and snapshot coverage"
                columns={[
                  {
                    key: "state",
                    header: "State / D.C.",
                    render: (s) => (
                      <div>
                        <span className="font-medium text-xs">{s.name}</span>
                        <span className="block font-mono text-[10px] text-ink-2">
                          FIPS {s.state_fips} · {s.disclosure} ({s.disclosure_basis})
                        </span>
                      </div>
                    ),
                  },
                  {
                    key: "status",
                    header: "Registry Status",
                    render: (s) => (
                      <span
                        className={`inline-block rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          s.status.startsWith("integrated")
                            ? "border-good/50 bg-good-soft text-good"
                            : s.status === "candidate"
                              ? "border-accent/50 bg-accent-soft text-accent"
                              : "border-line bg-surface-2 text-ink-2"
                        }`}
                      >
                        {JURISDICTION_STATUS_LABEL[s.status] ?? s.status}
                      </span>
                    ),
                  },
                  {
                    key: "measured",
                    header: "Measured in Snapshot",
                    className: "num",
                    render: (s) =>
                      s.measured ? (
                        <span className="tabular text-xs">
                          {s.measured.counties} counties
                          <span className="block text-[10px] text-ink-2">
                            {s.measured.population_share !== null ? `${(s.measured.population_share * 100).toFixed(1)}% pop` : ""} ·{" "}
                            {Object.keys(s.measured.by_evidence).join(", ")}
                          </span>
                        </span>
                      ) : (
                        <span className="text-xs text-ink-2">0 integrated</span>
                      ),
                  },
                  {
                    key: "sources",
                    header: "Sources, Terms & Cadence",
                    render: (s) => (
                      <div className="space-y-1 text-[11px] text-ink-2 max-w-md">
                        {s.survey?.result && (
                          <p className="text-[10px] text-ink-2">
                            Survey ({s.survey.checked ?? "2026-12"}): {s.survey.result}
                          </p>
                        )}
                        {s.sources.length === 0 ? (
                          <span>{s.status === "no_source_found" ? "Catalog search found no open feed (not proof of absence)" : "No public statewide feed surveyed"}</span>
                        ) : (
                          s.sources.map((src, i) => (
                            <div key={`${src.source_id ?? src.name ?? i}`}>
                              <strong className="text-ink">{src.source_id ?? src.name}</strong>:{" "}
                              {src.access ?? src.status ?? "checked"} · {src.commercial_use ?? "terms n/a"}
                              {src.history_from ? ` · from ${src.history_from}` : ""}
                              {src.update_frequency ? ` · ${src.update_frequency}` : ""}
                              {src.cost_usd !== undefined && src.cost_usd !== null ? ` · $${src.cost_usd}` : ""}
                            </div>
                          ))
                        )}
                      </div>
                    ),
                  },
                  {
                    key: "next",
                    header: "Next Action",
                    render: (s) => <span className="text-xs text-ink-2">{s.next_action ?? "—"}</span>,
                  },
                ]}
              />
              {env.data.commercial.length > 0 && (
                <div className="border-t border-line bg-surface-2 px-3 py-2 text-[11px] text-ink-2">
                  <strong className="text-ink">Commercial bulk options excluded by budget/terms:</strong>{" "}
                  {env.data.commercial
                    .map((c) => `${c.vendor ?? c.name ?? "Vendor"} (${c.cost_usd ?? "paid"}, ${c.terms ?? "commercial license"})`)
                    .join(" · ")}
                </div>
              )}
              {env.data.nondisclosure_alternatives && env.data.nondisclosure_alternatives.length > 0 && (
                <div className="border-t border-line bg-surface p-3 text-xs space-y-1.5">
                  <h3 className="font-semibold text-ink">Verified Nationwide Alternatives for Non-Disclosure States (Never Recorded Sale Prices)</h3>
                  <ul className="grid gap-2 sm:grid-cols-2">
                    {env.data.nondisclosure_alternatives.map((alt) => (
                      <li key={alt.name} className="rounded border border-line bg-surface-2 p-2 text-[11px] text-ink-2">
                        <strong className="text-ink">{alt.name}</strong>
                        {alt.coverage ? ` · ${alt.coverage}` : ""}
                        <span className="block text-warn mt-0.5">Is not: {alt.is_not}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div className="px-3 pb-3">
                <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            </div>
          )}
        </Async>
      </section>

      {/* Live Measured Coverage Registry (/api/v1/coverage/registry) */}
      <section className="panel overflow-hidden" aria-label="Live measured coverage registry">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Measured Nationwide Coverage Registry (<code>/api/v1/coverage/registry</code>)</h2>
            <p className="text-[11px] text-ink-2">
              {filteredRegistry.length.toLocaleString()} of {allRegistry.length.toLocaleString()} source × product × metric × geography × vintage series
              (ACS 1-year covers 65,000+ areas; ACS 5-year reflects full small-area universe).
            </p>
          </div>
          <button
            type="button"
            className="btn-terminal py-1 text-xs"
            disabled={filteredRegistry.length === 0}
            onClick={() => {
              const csv = buildCsv(
                [
                  "source_id",
                  "product",
                  "metric_code",
                  "geo_type",
                  "geo_vintage",
                  "universe",
                  "geographies",
                  "latest_with_value",
                  "coverage_share",
                  "latest_values",
                  "latest_unreliable",
                  "evidence_level",
                  "states_50_dc",
                  "puerto_rico",
                  "complete",
                  "usage_category",
                  "usage_status",
                ],
                filteredRegistry.map((r) => [
                  r.source_id,
                  r.product,
                  r.metric_code,
                  r.geo_type,
                  r.geo_vintage,
                  r.universe,
                  r.geographies,
                  r.latest_with_value,
                  r.coverage_share,
                  r.latest_values,
                  r.latest_unreliable,
                  r.evidence_level ?? "published_aggregate",
                  r.states_50_dc,
                  r.puerto_rico,
                  r.complete,
                  r.usage?.category ?? "",
                  r.usage?.status ?? "",
                ]),
                {
                  snapshotId: coverageRegistry.data?.snapshot_id ?? sel.snapshot,
                  asOf: sel.asOf ? `UNFILTERED_SNAPSHOT (requested as_of=${sel.asOf})` : null,
                  disclaimer: "live_coverage_registry",
                },
              );
              downloadCsv(`coverage-registry-${filteredRegistry.length}.csv`, csv);
            }}
          >
            Export Registry CSV ({filteredRegistry.length})
          </button>
        </div>

        <div className="grid gap-2 border-b border-line bg-surface-2 p-3 sm:grid-cols-2 lg:grid-cols-5 text-xs">
          <input
            type="search"
            className="control-input py-1"
            placeholder="Filter metric or vintage…"
            aria-label="Filter registry indicator"
            value={regQuery}
            onChange={(e) => setRegQuery(e.target.value)}
          />
          <select className="control-input py-1" aria-label="Filter registry geography type" value={regGeoFilter} onChange={(e) => setRegGeoFilter(e.target.value)}>
            <option value="">All geography types ({regGeoOptions.length})</option>
            {regGeoOptions.map((g) => (
              <option key={g} value={g}>
                {GEO_TYPE_LABEL[g] ?? g} ({g})
              </option>
            ))}
          </select>
          <select className="control-input py-1" aria-label="Filter registry product" value={regProductFilter} onChange={(e) => setRegProductFilter(e.target.value)}>
            <option value="">All products</option>
            {regProductOptions.map((p) => (
              <option key={p} value={p}>
                {productName(p)}
              </option>
            ))}
          </select>
          <select className="control-input py-1" aria-label="Filter registry source" value={regSourceFilter} onChange={(e) => setRegSourceFilter(e.target.value)}>
            <option value="">All sources</option>
            {regSourceOptions.map((s) => (
              <option key={s} value={s}>
                {sourceName(s)}
              </option>
            ))}
          </select>
          <select
            className="control-input py-1"
            aria-label="Filter registry evidence level"
            value={regEvidenceFilter}
            onChange={(e) => setRegEvidenceFilter(e.target.value)}
          >
            <option value="">All evidence levels</option>
            {Object.entries(EVIDENCE_LABEL).map(([k, lbl]) => (
              <option key={k} value={k}>
                {lbl}
              </option>
            ))}
          </select>
        </div>

        <Async state={coverageRegistry} empty="Coverage registry not built in this snapshot (requires transform v6+).">
          {(env) => (
            <div className="space-y-2">
              <VirtualTable
                rows={filteredRegistry}
                rowKey={(r) => `${r.source_id}-${r.product}-${r.metric_code}-${r.geo_type}-${r.geo_vintage}`}
                maxHeight={460}
                virtualizeThreshold={60}
                caption="Measured coverage registry separating universe, availability, reliability, and usability"
                columns={[
                  {
                    key: "series",
                    header: "Metric / Product / Type",
                    render: (r) => (
                      <div>
                        <span className="font-medium text-xs">{metrics.name(r.metric_code)}</span>
                        <span className="block font-mono text-[10px] text-ink-2">
                          {GEO_TYPE_LABEL[r.geo_type] ?? r.geo_type} · {r.geo_vintage} · {productName(r.product)}
                        </span>
                      </div>
                    ),
                  },
                  {
                    key: "universe",
                    header: "Universe & States",
                    className: "num",
                    render: (r) => (
                      <span className="tabular text-xs">
                        {r.universe.toLocaleString()} areas
                        <span className="block text-[10px] text-ink-2">
                          {r.states_50_dc}/51 (50+DC) · PR: {r.puerto_rico}
                        </span>
                      </span>
                    ),
                  },
                  {
                    key: "availability",
                    header: "Availability (Latest)",
                    className: "num",
                    render: (r) => (
                      <span className="tabular text-xs">
                        {r.latest_with_value.toLocaleString()} ({r.coverage_share !== null ? `${(r.coverage_share * 100).toFixed(1)}%` : "—"})
                        <span className="block text-[10px] text-ink-2">
                          {r.observations_with_value.toLocaleString()} obs ({r.first_period_end ?? "—"} – {r.last_period_end ?? "—"})
                        </span>
                      </span>
                    ),
                  },
                  {
                    key: "reliability",
                    header: "Reliability (CV>30%)",
                    className: "num",
                    render: (r) => (
                      <span className="tabular text-xs">
                        {r.latest_unreliable.toLocaleString()} / {r.latest_values.toLocaleString()}
                        <span className={`block text-[10px] ${r.complete ? "text-good" : "text-ink-2"}`}>
                          {r.complete ? "Complete release" : "Partial universe"}
                        </span>
                      </span>
                    ),
                  },
                  {
                    key: "usability",
                    header: "Evidence & Usability",
                    render: (r) => (
                      <span className="text-xs">
                        <span className="rounded border border-line bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold">
                          {EVIDENCE_LABEL[r.evidence_level ?? "published_aggregate"] ?? r.evidence_level} · Cat {r.usage?.category ?? "?"}
                        </span>
                        <span className="block text-[10px] text-ink-2">
                          {r.usage?.status ?? "unknown"} · Cred: {r.usage?.credentials ?? "—"}
                        </span>
                      </span>
                    ),
                  },
                ]}
              />
              <div className="px-3 pb-3">
                <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            </div>
          )}
        </Async>
      </section>

      {/* Searchable, Multi-Filter Series Coverage Explorer */}
      <section className="panel overflow-hidden" aria-label="Series coverage filter table">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Indicator &amp; Series Coverage Explorer (<code>/api/v1/data/quality</code>)</h2>
            <p className="text-[11px] text-ink-2">
              {filteredSeries.length.toLocaleString()} of {allSeries.length.toLocaleString()} live snapshot series shown.
            </p>
          </div>
          {health.data?.current_snapshot && (
            <span className="font-mono text-xs text-ink-2">Snapshot {sel.snapshot ?? health.data.current_snapshot}</span>
          )}
        </div>

        <div className="grid gap-2 border-b border-line bg-surface-2 p-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7 text-xs">
          <input
            type="search"
            className="control-input py-1"
            placeholder="Search indicator…"
            aria-label="Filter indicator"
            value={indicatorQuery}
            onChange={(e) => setIndicatorQuery(e.target.value)}
          />
          <select className="control-input py-1" aria-label="Filter source" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
            <option value="">All sources</option>
            {sourceOptions.map((s) => (
              <option key={s} value={s}>
                {sourceName(s)}
              </option>
            ))}
          </select>
          <select className="control-input py-1" aria-label="Filter geography" value={geoFilter} onChange={(e) => setGeoFilter(e.target.value)}>
            <option value="">All geographies</option>
            {geoOptions.map((g) => (
              <option key={g} value={g}>
                {GEO_TYPE_LABEL[g] ?? g}
              </option>
            ))}
          </select>
          <input
            type="text"
            className="control-input py-1"
            placeholder="Period (e.g. 2024)"
            aria-label="Filter historical period"
            value={periodFilter}
            onChange={(e) => setPeriodFilter(e.target.value)}
          />
          <select
            className="control-input py-1"
            aria-label="Filter freshness"
            value={freshnessFilter}
            onChange={(e) => setFreshnessFilter(e.target.value as FreshnessStatus | "")}
          >
            <option value="">All freshness</option>
            <option value="fresh">Fresh</option>
            <option value="stale_period">Stale period</option>
            <option value="refresh_overdue">Refresh overdue</option>
            <option value="missing">Missing</option>
          </select>
          <select
            className="control-input py-1"
            aria-label="Filter reliability state"
            value={reliabilityFilter}
            onChange={(e) => setReliabilityFilter(e.target.value as QualityState | "")}
          >
            <option value="">All reliability states</option>
            <option value="ok">OK</option>
            <option value="unreliable">Unreliable (CV &gt; 30%)</option>
            <option value="incomplete">Incomplete</option>
            <option value="undated">Undated</option>
            <option value="unavailable">Unavailable</option>
            <option value="stale">Stale</option>
          </select>
          <select
            className="control-input py-1"
            aria-label="Filter access restriction"
            value={accessFilter}
            onChange={(e) => setAccessFilter(e.target.value as AccessClassification | "")}
          >
            <option value="">All access tiers</option>
            {Object.entries(ACCESS_LABEL).map(([k, lbl]) => (
              <option key={k} value={k}>
                {lbl}
              </option>
            ))}
          </select>
        </div>

        <Async state={quality}>
          {(env) => (
            <div className="space-y-2">
              <VirtualTable
                rows={filteredSeries}
                rowKey={(r) => `${r.metric_code}-${r.geo_type}-${r.category}-${r.product}`}
                maxHeight={480}
                virtualizeThreshold={60}
                caption="Filtered nationwide indicator series coverage"
                columns={[
                  {
                    key: "metric",
                    header: "Indicator",
                    render: (r) => (
                      <div>
                        <span className="font-medium">{metrics.name(r.metric_code)}</span>
                        <span className="block font-mono text-[10px] text-ink-2">
                          {r.metric_code}
                          {r.category ? `@${r.category}` : ""} · {productName(r.product)}
                        </span>
                      </div>
                    ),
                  },
                  {
                    key: "geo",
                    header: "Geography",
                    render: (r) => GEO_TYPE_LABEL[r.geo_type] ?? r.geo_type,
                  },
                  {
                    key: "source",
                    header: "Source",
                    render: (r) => <span className="text-xs">{sourceName(r.source_id)}</span>,
                  },
                  {
                    key: "period",
                    header: "Latest Period",
                    render: (r) => (
                      <span className="tabular text-xs">
                        {r.period_label}
                        <span className="block text-[10px] text-ink-2">Avail. {formatDate(r.available_from)}</span>
                      </span>
                    ),
                  },
                  {
                    key: "coverage",
                    header: "With Value / Published",
                    className: "num",
                    render: (r) => (
                      <span className="tabular text-xs">
                        {r.with_value.toLocaleString()} / {r.published_rows.toLocaleString()}
                        {r.unreliable > 0 && <span className="block text-[10px] text-critical">{r.unreliable.toLocaleString()} CV&gt;30%</span>}
                      </span>
                    ),
                  },
                  {
                    key: "status",
                    header: "Status",
                    render: (r) => (
                      <div className="flex flex-wrap gap-1">
                        <StatusChip status={seriesStatusOf(r)} />
                        {r.by_design && <span className="text-[10px] text-ink-2">(by design)</span>}
                      </div>
                    ),
                  },
                ]}
              />
              <div className="px-3 pb-3">
                <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            </div>
          )}
        </Async>
      </section>

      {/* Backend Live Source Register (/api/v1/coverage/sources) */}
      {coverageSources.data && (
        <section className="panel overflow-hidden" aria-label="Backend live source classification register">
          <div className="panel-header">
            <h2 className="panel-title">Live Backend Source Register (<code>/api/v1/coverage/sources</code>)</h2>
            <span className="text-xs text-ink-2">{coverageSources.data.data.length} registered backend sources (Cat A–E)</span>
          </div>
          <div className="overflow-x-auto">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Source ID</th>
                  <th scope="col">Category</th>
                  <th scope="col">Status</th>
                  <th scope="col">Credentials</th>
                  <th scope="col">Commercial / Redist.</th>
                  <th scope="col">Notes</th>
                </tr>
              </thead>
              <tbody>
                {coverageSources.data.data.map((s) => (
                  <tr key={s.source_id}>
                    <td className="font-mono text-xs">{s.source_id}</td>
                    <td>
                      <span className="rounded border border-line bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold">
                        {String(s.category ?? "—")}
                      </span>
                    </td>
                    <td className="text-xs">{String(s.status ?? "—")}</td>
                    <td className="text-xs text-ink-2">{String(s.credentials ?? "—")}</td>
                    <td className="text-xs text-ink-2">
                      {String(s.commercial_use ?? "—")} / {String(s.redistribution ?? "—")}
                    </td>
                    <td className="text-xs text-ink-2">{typeof s.notes === "string" ? s.notes : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Source & Credential Readiness Registry */}
      <section className="panel overflow-hidden" aria-label="Nationwide source registry and restrictions">
        <div className="panel-header">
          <h2 className="panel-title">Nationwide Source Licensing, Credentials &amp; Storage Budget Registry</h2>
          <span className="text-xs text-ink-2">{NATIONWIDE_SOURCE_REGISTRY.length} verified sources</span>
        </div>
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Source</th>
                <th scope="col">Domain</th>
                <th scope="col">Access Classification</th>
                <th scope="col">Credentials / Cost</th>
                <th scope="col">Est. Storage</th>
                <th scope="col">Licensing &amp; Impact</th>
              </tr>
            </thead>
            <tbody>
              {NATIONWIDE_SOURCE_REGISTRY.map((s) => (
                <tr key={s.sourceId}>
                  <td className="font-medium">
                    <a href={s.termsUrl} target="_blank" rel="noopener" className="text-accent hover:underline">
                      {s.name}
                    </a>
                  </td>
                  <td className="text-xs text-ink-2">{s.domain}</td>
                  <td>
                    <span className="rounded border border-line bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold">
                      {ACCESS_LABEL[s.accessClass]}
                    </span>
                  </td>
                  <td className="text-xs">
                    {s.credentialEnv ? <code className="text-warn">{s.credentialEnv}</code> : "None"}
                    <span className="block text-[10px] text-ink-2">{s.cost}</span>
                  </td>
                  <td className="font-mono text-[11px] text-ink-2">{s.storageEstimate}</td>
                  <td className="text-xs text-ink-2">
                    {s.licensingSummary} <span className="block text-[10px] text-ink">{s.credentialImpact}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
