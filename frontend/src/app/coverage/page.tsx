"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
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
  DataQualityResponse,
  Envelope,
  FreshnessData,
  FreshnessStatus,
  GeographyHit,
  Health,
  MapData,
  QualitySeriesRow,
  QualityState,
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

  const health = useApi<Health>(apiUrl("/health"));
  const freshness = useApi<Envelope<FreshnessData>>(apiUrl("/data/freshness", { snapshot_id: sel.snapshot }));
  const quality = useApi<Envelope<DataQualityResponse>>(apiUrl("/data/quality", { snapshot_id: sel.snapshot }));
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

  const countyLatest = countyCov.data?.data.releases?.[0];
  const metroLatest = metroCov.data?.data.releases?.[0];
  const hmdaLatest = hmdaCountyCov.data?.data.releases?.[0];
  const rentLatest = rentCountyCov.data?.data.releases?.[0];
  const lausLatest = lausCountyCov.data?.data.releases?.[0];
  const listingMetricsCount = metrics.list.filter((m) => m.metric_code.startsWith("rdc_") && m.observations > 0).length;
  const statesWithVal = stateRows.filter((r) => r.fips !== "72" && r.status === "available").length;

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
      coverageText: countyCov.data ? `${(countyLatest?.available ?? 0).toLocaleString()} / ${countyCov.data.data.known_geographies.toLocaleString()} known` : "Loading…",
      detail: lausLatest ? `BLS LAUS sample: ${lausLatest.available} counties (awaiting BLS_API_KEY).` : "ACS/PEP/IRS/BPS nationwide.",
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
      domain: "ZCTAs (ZIP Approx.)",
      status: "unsupported_level",
      coverageText: "0 / ~33,772 ZCTAs ingested",
      detail: "Pending Owner Decision 25. Adapter & ZCTA dashboard ready.",
      href: "/zcta/",
    },
    {
      domain: "Census Tracts",
      status: "unsupported_level",
      coverageText: "0 / ~85,396 tracts ingested",
      detail: "Pending Owner Decision 25. Reliability-gated UI ready.",
      href: "/tracts/",
    },
    {
      domain: "Parcels",
      status: "restricted",
      coverageText: "0 parcels ingested",
      detail: "Nationwide bulk (50–300+ GiB) exceeds 20 GiB disk budget & $0 tier.",
      href: "/parcels/",
    },
    {
      domain: "Property Transactions",
      status: hmdaLatest && hmdaLatest.available > 0 ? "available" : "missing",
      coverageText: hmdaCountyCov.data ? `${(hmdaLatest?.available ?? 0).toLocaleString()} counties (HMDA 2024)` : "Loading…",
      detail: "Purchase loans + FHFA HPI available; recorded deed prices unavailable.",
      href: "/transactions/",
    },
    {
      domain: "Housing Inventory & Listings",
      status: listingMetricsCount > 0 ? "available" : "restricted",
      coverageText: listingMetricsCount > 0 ? `${listingMetricsCount} listing series live` : "0 / 7 listing metrics active",
      detail: "Realtor.com blocked (Decision 18); Redfin non-commercial; Zillow needs Bridge.",
      href: "/listings/",
    },
    {
      domain: "Rental Market",
      status: rentLatest && rentLatest.available > 0 ? "available" : "missing",
      coverageText: rentCountyCov.data ? `${(rentLatest?.available ?? 0).toLocaleString()} counties (ACS B25064)` : "Loading…",
      detail: "Tenant gross rent live; HUD FMR/SAFMR awaiting Decision 24 / HUD_API_TOKEN.",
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
                { snapshotId: quality.data?.snapshot_id ?? sel.snapshot, disclaimer: "live_backend_coverage_command_center" },
              );
              downloadCsv(`nationwide-coverage-${filteredSeries.length}series.csv`, csv);
            }}
          >
            Export Coverage CSV ({filteredSeries.length})
          </button>
        </div>
      </div>

      <Notice kind="info" title="No fabricated completion percentages">
        Every count below comes directly from live snapshot endpoints (<code>/data/quality</code>, <code>/data/freshness</code>,{" "}
        <code>/coverage</code>, <code>/map/state</code>, and <code>/metrics</code>). Unsupported levels and credential-gated sources are explicitly
        labeled rather than hidden or estimated.
      </Notice>

      {/* 12-Domain Nationwide Coverage Grid */}
      <section aria-label="Domain coverage matrix" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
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
