"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoSearch } from "@/components/GeoSearch";
import { ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { VirtualTable } from "@/components/VirtualTable";
import { buildCsv, downloadCsv } from "@/lib/export";
import { defaultCategoryForMetric, formatGrowth, formatMoe, formatObservationValue, formatValue, FREQUENCY_OPTIONS_BY_METRIC, GEO_TYPE_LABEL, missingReasonText, productName } from "@/lib/format";
import { geoKey, useSelection } from "@/lib/selection";
import { useWorkspace } from "@/lib/workspace";
import type { MapRegionPreset } from "@/maps/geometryScale";
import { AVAILABILITY_COLORS, CLASS_COLORS, MarketMap, NA_COLOR, RELIABILITY_COLORS, type Boundaries, type MapOverlayMode } from "@/maps/MarketMap";
import { apiUrl, useApi } from "@/services/api";
import type { Coverage, Envelope, GeographyDetail, MapData, MapGeoType, Observation, Profile, Signals } from "@/types/api";

const SUPPORTED_MAP_GEOS: MapGeoType[] = ["state", "metro", "county"];
const ALL_MAP_GEO_OPTIONS: { type: MapGeoType; supported: boolean; href?: string }[] = [
  { type: "state", supported: true },
  { type: "metro", supported: true },
  { type: "county", supported: true },
  { type: "micro", supported: false, href: "/tracts/?small_type=micro" },
  { type: "county_subdivision", supported: false, href: "/tracts/?small_type=county_subdivision" },
  { type: "place", supported: false, href: "/tracts/?small_type=place" },
  { type: "zcta", supported: false, href: "/zcta/" },
  { type: "zip", supported: false, href: "/zcta/?small_type=zip" },
  { type: "zip3", supported: false, href: "/zcta/?small_type=zip3" },
  { type: "tract", supported: false, href: "/tracts/?small_type=tract" },
  { type: "block_group", supported: false, href: "/tracts/?small_type=block_group" },
  { type: "permit_office", supported: false, href: "/tracts/?small_type=permit_office" },
  { type: "parcel", supported: false, href: "/parcels/" },
];
const DISTRIBUTIONS = /_distribution$/;

const QUICK_OVERLAYS: [string, string][] = [
  ["acs_median_home_value", "Home value"],
  ["uad_median_appraised_value", "UAD appraisal"],
  ["acs_median_contract_rent", "Contract rent"],
  ["acs_median_owner_costs", "Owner costs"],
  ["acs_median_household_income", "Income"],
  ["acs_price_to_income", "Price/Income"],
  ["acs_rental_vacancy_rate", "Rental vac."],
  ["demand_pressure", "Demand pressure"],
  ["irs_net_migration_rate_filer", "IRS migration"],
  ["bps_units_total", "Permits (BPS)"],
  ["qcew_employment", "QCEW jobs"],
  ["fhfa_hpi_po_sa", "FHFA HPI"],
];

export default function MapPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const ws = useWorkspace();
  const [tableQuery, setTableQuery] = useState("");
  const [sortBy, setSortBy] = useState<"value_desc" | "value_asc" | "name">("value_desc");
  const [benchmark, setBenchmark] = useState<string | null>(null);
  const [tableOpen, setTableOpen] = useState(false);
  const [regionPreset, setRegionPreset] = useState<MapRegionPreset>("contiguous");
  const [overlayMode, setOverlayMode] = useState<MapOverlayMode>("value");
  const [simplifyDetail, setSimplifyDetail] = useState(true);
  const [viewportCulling, setViewportCulling] = useState(false);
  const [showStateBorders, setShowStateBorders] = useState(true);
  const [showClusters, setShowClusters] = useState(false);
  const [mapStats, setMapStats] = useState<{ rendered: number; total: number; zoom: number; simplifiedTolerance: number } | null>(null);

  const requestedGeo = (sel.get("map_geo") ?? "county") as MapGeoType;
  const isBackendMapSupported = (SUPPORTED_MAP_GEOS as string[]).includes(requestedGeo);
  const geoType: MapGeoType = isBackendMapSupported ? requestedGeo : "county";
  const stateFilter = geoType === "county" && /^\d{2}$/.test(sel.get("state") ?? "") ? sel.get("state") : null;
  const metric = sel.get("metric") ?? "acs_median_home_value";
  const freqOptions = FREQUENCY_OPTIONS_BY_METRIC[metric] ?? null;
  const category = defaultCategoryForMetric(metric, sel.get("category"));
  const options = metrics.list.filter((m) => m.observations > 0 && !DISTRIBUTIONS.test(m.metric_code) && m.status !== "blocked_pending_owner_decision");
  const availableCodes = useMemo(() => new Set(options.map((m) => m.metric_code)), [options]);

  const cov = useApi<Envelope<Coverage>>(
    isBackendMapSupported ? apiUrl("/coverage", { metric, geo_type: geoType, snapshot_id: sel.snapshot }) : null,
  );
  const products = [...new Set((cov.data?.data.releases ?? []).map((r) => r.product))];
  const best = (cov.data?.data.releases ?? []).reduce<{ product: string; available: number } | null>(
    (a, r) => (!a || r.available > a.available ? { product: r.product, available: r.available } : a),
    null,
  );
  const explicitProduct = sel.get("product");
  const productFilter = explicitProduct && (!products.length || products.includes(explicitProduct)) ? explicitProduct : null;

  // Fire /map/{geoType} in parallel with /coverage and /boundaries/{geoType} rather than waiting on a sequential coverage round-trip.
  const values = useApi<Envelope<MapData>>(
    isBackendMapSupported ? apiUrl(`/map/${geoType}`, { metric, product: productFilter, category, ...sel.apiParams }) : null,
  );
  const product = productFilter ?? values.data?.data.product ?? best?.product ?? null;
  const bounds = useApi<Boundaries>(isBackendMapSupported ? apiUrl(`/boundaries/${geoType}`, { snapshot_id: sel.snapshot }) : null);
  const stateBounds = useApi<Boundaries>(
    geoType === "state" ? null : apiUrl("/boundaries/state", { snapshot_id: sel.snapshot }),
  );

  const names = useMemo(() => new Map((bounds.data?.features ?? []).map((f) => [f.properties.geo_id, f.properties.name])), [bounds.data]);
  const stateOptions = useMemo(
    () =>
      [...(stateBounds.data?.features ?? [])]
        .map((f) => ({ id: f.properties.geo_id, name: f.properties.name }))
        .sort((a, b) => a.name.localeCompare(b.name)),
    [stateBounds.data],
  );

  const selectedId = sel.geo?.type === geoType ? sel.geo.id : null;
  const selectedGeoDetail = useApi<Envelope<GeographyDetail>>(
    sel.geo ? apiUrl(`/geographies/${sel.geo.type}/${sel.geo.id}`, { snapshot_id: sel.snapshot }) : null,
  );
  const selectedProfile = useApi<Envelope<Profile>>(
    sel.geo ? apiUrl(`/geographies/${sel.geo.type}/${sel.geo.id}/profile`, sel.apiParams) : null,
  );
  const selectedSignals = useApi<Envelope<Signals>>(
    sel.geo ? apiUrl(`/geographies/${sel.geo.type}/${sel.geo.id}/signals`, sel.apiParams) : null,
  );

  const selectedObs = (code: string): Observation | undefined => {
    if (!selectedProfile.data) return undefined;
    const all = Object.values(selectedProfile.data.data).flat();
    return all.find((o) => o.metric_code === code && o.category === "" && o.product === "acs1")
      ?? all.find((o) => o.metric_code === code && o.category === "");
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Geographic Intelligence &amp; Scalable Choropleth</h1>
          <p className="text-xs text-ink-2">
            Nationwide spatial explorer across all 50 states, D.C., Puerto Rico, metros, and counties, with zoom-dependent simplification and viewport culling.
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5 text-[11px]">
          <Link href={sel.href("/zcta/")} className="rounded border border-line bg-surface px-2 py-0.5 text-ink-2 hover:border-accent hover:text-ink">
            ZCTA Intelligence
          </Link>
          <Link href={sel.href("/tracts/")} className="rounded border border-line bg-surface px-2 py-0.5 text-ink-2 hover:border-accent hover:text-ink">
            Census Tracts
          </Link>
          <Link href={sel.href("/parcels/")} className="rounded border border-line bg-surface px-2 py-0.5 text-ink-2 hover:border-accent hover:text-ink">
            Parcels
          </Link>
        </div>
      </div>

      {sel.geo && (
        <div className="panel px-3 py-2">
          <GeoBreadcrumbs
            geoType={sel.geo.type}
            geoId={sel.geo.id}
            geoName={selectedGeoDetail.data?.data.vintages[0]?.name ?? names.get(sel.geo.id)}
            geoVintage={selectedGeoDetail.data?.data.vintages[0]?.geo_vintage}
            metros={selectedGeoDetail.data?.data.metros}
            compact
          />
        </div>
      )}

      {/* Filter & Spatial Drill-Down Controls */}
      <div className="panel p-3 space-y-2.5">
        <div className="flex flex-wrap items-end gap-3 min-w-0">
          <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Geography Level
            <select
              className="control-input max-w-full"
              value={requestedGeo}
              onChange={(e) => sel.update({ map_geo: e.target.value, product: null, state: null })}
            >
              {ALL_MAP_GEO_OPTIONS.map((g) => (
                <option key={g.type} value={g.type}>
                  {GEO_TYPE_LABEL[g.type]} {g.supported ? "" : g.type === "parcel" ? "(Gated)" : "(Small-Area Point / Rankings)"}
                </option>
              ))}
            </select>
          </label>

          <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Region / Viewport
            <select
              aria-label="Region viewport"
              className="control-input max-w-full"
              value={regionPreset}
              onChange={(e) => setRegionPreset(e.target.value as MapRegionPreset)}
            >
              <option value="contiguous">Contiguous 48 States</option>
              <option value="all_us">All U.S. (AK, HI, Contiguous, PR)</option>
              <option value="alaska">Alaska (02)</option>
              <option value="hawaii">Hawaii (15)</option>
              <option value="puerto_rico">Puerto Rico (72)</option>
            </select>
          </label>

          {geoType === "county" && (
            <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              Focus State (Drill-down)
              <select
                className="control-input max-w-full"
                value={stateFilter ?? ""}
                onChange={(e) => sel.update({ state: e.target.value || null })}
              >
                <option value="">All U.S. states</option>
                {stateOptions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.id})
                  </option>
                ))}
              </select>
            </label>
          )}

          <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Measure
            <select
              className="control-input max-w-[min(24rem,100%)]"
              value={metric}
              onChange={(e) => sel.update({ metric: e.target.value, category: null, product: null })}
            >
              {options.map((m) => (
                <option key={m.metric_code} value={m.metric_code}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>

          {freqOptions && (
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              Frequency
              <select className="control-input" value={category} onChange={(e) => sel.update({ category: e.target.value })}>
                {freqOptions.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
          )}

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Product
            <select
              className="control-input"
              value={product ?? ""}
              onChange={(e) => sel.update({ product: e.target.value })}
              disabled={!products.length}
            >
              {products.map((p) => (
                <option key={p} value={p}>
                  {productName(p)}
                </option>
              ))}
            </select>
          </label>

          <GeoSearch
            snapshot={sel.snapshot}
            label="Jump to area"
            geoTypes={["state", "metro", "county"]}
            onSelect={(h) => {
              const targetGeo = h.geo_type as MapGeoType;
              sel.update({
                map_geo: targetGeo,
                geo: `${targetGeo}:${h.geo_id}`,
                state: targetGeo === "county" ? h.geo_id.slice(0, 2) : null,
                product: null,
              });
            }}
          />

          {values.data && (
            <button
              type="button"
              className="btn-terminal"
              onClick={() => {
                const env = values.data!;
                const d = env.data;
                const filtered = stateFilter ? d.values.filter((v) => v.geo_id.startsWith(stateFilter)) : d.values;
                const csv = buildCsv(
                  ["geo_type", "geo_id", "name", "period", "value", "moe", "unit", "reliability", "missing_reason"],
                  filtered.map((v) => [
                    geoType,
                    v.geo_id,
                    names.get(v.geo_id) ?? v.geo_id,
                    v.period_label,
                    v.value,
                    v.moe,
                    v.unit,
                    v.reliability,
                    v.missing_reason,
                  ]),
                  { snapshotId: env.snapshot_id, asOf: env.available_as_of, releaseId: d.release_id, attribution: env.attribution },
                );
                downloadCsv(`map-${geoType}-${d.metric}-${d.release_id}.csv`, csv);
              }}
            >
              Export Map CSV
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 border-t border-line pt-2 text-xs">
          <span className="text-ink-2">Overlays:</span>
          {QUICK_OVERLAYS.filter(([code]) => availableCodes.size === 0 || availableCodes.has(code)).map(([code, lbl]) => (
            <button
              key={code}
              type="button"
              onClick={() => sel.update({ metric: code, product: null })}
              className={`rounded border px-2 py-0.5 text-xs ${
                metric === code ? "border-ink bg-ink text-white" : "border-line bg-surface text-ink-2 hover:border-ink hover:text-ink"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-1.5">
              <span className="text-ink-2">Layer:</span>
              <select
                aria-label="Map layer mode"
                className="control-input py-0.5 text-xs"
                value={overlayMode}
                onChange={(e) => setOverlayMode(e.target.value as MapOverlayMode)}
              >
                <option value="value">Metric Quintiles</option>
                <option value="availability">Data Availability Overlay</option>
                <option value="reliability">Statistical Reliability (CV)</option>
              </select>
            </label>
            <label className="flex items-center gap-1 text-ink-2">
              <input type="checkbox" checked={simplifyDetail} onChange={(e) => setSimplifyDetail(e.target.checked)} />
              Zoom simplification
            </label>
            <label className="flex items-center gap-1 text-ink-2">
              <input type="checkbox" checked={viewportCulling} onChange={(e) => setViewportCulling(e.target.checked)} />
              Viewport culling
            </label>
            <label className="flex items-center gap-1 text-ink-2">
              <input type="checkbox" checked={showStateBorders} onChange={(e) => setShowStateBorders(e.target.checked)} />
              State borders
            </label>
            <label className="flex items-center gap-1 text-ink-2">
              <input type="checkbox" checked={showClusters} onChange={(e) => setShowClusters(e.target.checked)} />
              Centroid clusters
            </label>
          </div>
          {mapStats && (
            <span className="font-mono text-[11px] text-ink-2 tabular">
              Rendered {mapStats.rendered.toLocaleString()}/{mapStats.total.toLocaleString()} polygons · z{mapStats.zoom.toFixed(1)}
              {mapStats.simplifiedTolerance > 0 ? ` · tol ${mapStats.simplifiedTolerance}°` : " · full detail"}
            </span>
          )}
        </div>
      </div>

      {!isBackendMapSupported && (
        <Notice kind="warning" title={`${GEO_TYPE_LABEL[requestedGeo] ?? requestedGeo}: no polygon choropleth layer`}>
          Small-area polygons are not built into static browser map bundles (to respect browser memory and disk limits). Point coordinates (
          <code>lat</code>/<code>lon</code>), radius search (<code>/api/v1/small-areas/near</code>), and rankings are live in{" "}
          <Link href={sel.href(ALL_MAP_GEO_OPTIONS.find((x) => x.type === requestedGeo)?.href ?? "/tracts/")} className="text-accent underline">
            {GEO_TYPE_LABEL[requestedGeo] ?? requestedGeo} Explorer
          </Link>
          ; switch back to State, Metro, or County above for polygon choropleths.
        </Notice>
      )}

      {isBackendMapSupported && cov.data && !products.length && (
        <p className="text-sm text-ink-2">
          No {metrics.name(metric)} values for {GEO_TYPE_LABEL[geoType].toLowerCase()} geographies in this snapshot.
        </p>
      )}

      <Async state={values} empty="No values for this measure, geography and date.">
        {(env) => {
          const d = env.data;
          const ranges = CLASS_COLORS.map((c, i) => ({
            color: c,
            from: i === 0 ? null : d.breaks[i - 1],
            to: i < d.breaks.length ? d.breaks[i] : null,
          }));
          const missing = (names.size || 0) - d.values.filter((v) => v.value !== null).length;

          const scopedRows = d.values.filter((v) => {
            if (stateFilter && !v.geo_id.startsWith(stateFilter)) return false;
            if (!tableQuery.trim()) return true;
            const q = tableQuery.trim().toLowerCase();
            const nm = (names.get(v.geo_id) ?? "").toLowerCase();
            return nm.includes(q) || v.geo_id.toLowerCase().includes(q);
          });
          const sortedRows = [...scopedRows].sort((a, b) => {
            if (sortBy === "name") return (names.get(a.geo_id) ?? a.geo_id).localeCompare(names.get(b.geo_id) ?? b.geo_id);
            if (sortBy === "value_asc") return (a.value ?? Infinity) - (b.value ?? Infinity);
            return (b.value ?? -Infinity) - (a.value ?? -Infinity);
          });

          return (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-2">
                <p>
                  <strong className="text-ink">{metrics.name(d.metric)}</strong> · {productName(d.product)} · {d.period_label} · release{" "}
                  <code>{d.release_id}</code> · {d.published.toLocaleString()} published ({d.null_values.toLocaleString()} null)
                </p>
                {stateFilter && (
                  <button type="button" className="text-accent underline" onClick={() => sel.update({ state: null })}>
                    Reset state zoom ({stateFilter})
                  </button>
                )}
              </div>

              <div className="grid gap-3 lg:grid-cols-[1fr_21rem]">
                <Async state={bounds} empty="No boundaries in this snapshot.">
                  {(b) => (
                    <MarketMap
                      boundaries={b}
                      data={d}
                      selectedId={selectedId}
                      focusPrefix={stateFilter}
                      regionPreset={regionPreset}
                      overlayMode={overlayMode}
                      simplifyDetail={simplifyDetail}
                      viewportCulling={viewportCulling}
                      showClusters={showClusters}
                      stateOverlays={showStateBorders && geoType !== "state" ? stateBounds.data : null}
                      onViewportStats={setMapStats}
                      label={`${metrics.name(d.metric)} by ${GEO_TYPE_LABEL[geoType].toLowerCase()}`}
                      onSelect={(id) => sel.update({ geo: `${geoType}:${id}` })}
                    />
                  )}
                </Async>

                <aside className="space-y-3">
                  <section aria-label="Legend" className="panel p-3 text-xs">
                    <h2 className="mb-2 text-[11px] font-bold uppercase tracking-wider text-ink-2">
                      {overlayMode === "reliability"
                        ? "Statistical reliability (CV)"
                        : overlayMode === "availability"
                          ? "Data availability status"
                          : "Quintiles of published values"}
                    </h2>
                    {overlayMode === "reliability" ? (
                      <ul className="space-y-1.5">
                        <li className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-xs border border-line" style={{ background: RELIABILITY_COLORS.reliable }} aria-hidden="true" />
                          Reliable (CV ≤ 15%)
                        </li>
                        <li className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-xs border border-line" style={{ background: RELIABILITY_COLORS.use_caution }} aria-hidden="true" />
                          Use with caution (CV 15–30%)
                        </li>
                        <li className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-xs border border-line" style={{ background: RELIABILITY_COLORS.unreliable }} aria-hidden="true" />
                          Unreliable (CV &gt; 30%)
                        </li>
                        <li className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-xs border border-axis" style={{ background: NA_COLOR }} aria-hidden="true" />
                          No MOE / Administrative count
                        </li>
                      </ul>
                    ) : overlayMode === "availability" ? (
                      <ul className="space-y-1.5">
                        <li className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-xs border border-line" style={{ background: AVAILABILITY_COLORS.published }} aria-hidden="true" />
                          Published non-null ({d.published.toLocaleString()})
                        </li>
                        <li className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-xs border border-line" style={{ background: AVAILABILITY_COLORS.null_suppressed }} aria-hidden="true" />
                          Published null / suppressed ({d.null_values.toLocaleString()})
                        </li>
                        <li className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-xs border border-axis" style={{ background: AVAILABILITY_COLORS.absent }} aria-hidden="true" />
                          Absent from release ({Math.max(0, missing - d.null_values).toLocaleString()})
                        </li>
                      </ul>
                    ) : (
                      <ul className="space-y-1.5">
                        {(d.breaks.length ? ranges : [ranges[2]]).map((r) => (
                          <li key={r.color} className="flex items-center gap-2 tabular">
                            <span className="swatch inline-block h-3 w-5 rounded-xs border border-line" style={{ background: r.color }} aria-hidden="true" />
                            {d.breaks.length
                              ? r.from === null
                                ? `≤ ${formatValue(r.to, d.unit)}`
                                : r.to === null
                                  ? `> ${formatValue(r.from, d.unit)}`
                                  : `${formatValue(r.from, d.unit)} – ${formatValue(r.to, d.unit)}`
                              : "Published value (too few for quintiles)"}
                          </li>
                        ))}
                        <li className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-xs border border-axis" style={{ background: NA_COLOR }} aria-hidden="true" />
                          Unavailable ({Math.max(0, missing).toLocaleString()}): not published or not in release
                        </li>
                      </ul>
                    )}
                    {(() => {
                      const pubAll = d.values.filter((v): v is typeof v & { value: number } => v.value !== null).map((v) => v.value).sort((a, b) => a - b);
                      const medAll = pubAll.length ? pubAll[Math.floor(pubAll.length / 2)] : null;
                      const pubState = stateFilter
                        ? d.values.filter((v): v is typeof v & { value: number } => v.geo_id.startsWith(stateFilter) && v.value !== null).map((v) => v.value).sort((a, b) => a - b)
                        : [];
                      const medState = pubState.length ? pubState[Math.floor(pubState.length / 2)] : null;
                      return (
                        <div className="mt-2.5 border-t border-line pt-2 text-[11px] text-ink-2 tabular space-y-0.5">
                          <p>National {GEO_TYPE_LABEL[geoType].toLowerCase()} median: <strong className="text-ink">{formatValue(medAll, d.unit)}</strong></p>
                          {stateFilter && (
                            <p>State {stateFilter} median ({pubState.length} published): <strong className="text-ink">{formatValue(medState, d.unit)}</strong></p>
                          )}
                        </div>
                      );
                    })()}
                  </section>

                  {sel.geo && sel.geo.type !== geoType && (
                    <p className="panel p-3 text-xs text-ink-2">
                      Active market is a {GEO_TYPE_LABEL[sel.geo.type].toLowerCase()}. Switch Geography to highlight it on the map, or click an area.
                    </p>
                  )}

                  {sel.geo && (
                    <section className="panel p-3 text-xs space-y-2.5" aria-label="Selected market inspector">
                      <div className="flex items-start justify-between gap-2 border-b border-line pb-2">
                        <div>
                          <span className="text-[10px] font-bold uppercase tracking-wider text-accent">
                            {GEO_TYPE_LABEL[sel.geo.type]} · {sel.geo.id}
                          </span>
                          <h2 className="text-sm font-semibold text-ink">
                            {selectedGeoDetail.data?.data.vintages[0]?.name ?? names.get(sel.geo.id) ?? sel.geo.id}
                          </h2>
                        </div>
                      </div>

                      {selectedId && (() => {
                        const v = d.values.find((x) => x.geo_id === selectedId);
                        return (
                          <div className="rounded border border-line bg-surface-2 p-2">
                            <span className="text-[10px] uppercase tracking-wider text-ink-2">Mapped indicator</span>
                            <p className="text-base font-semibold tabular text-ink">
                              {v ? `${formatValue(v.value, v.unit)} ${formatMoe(v.moe, v.unit) ?? ""}` : "Unavailable: not in this release"}
                            </p>
                          </div>
                        );
                      })()}

                      {selectedProfile.data && (
                        <dl className="space-y-1 text-[11px]">
                          {[
                            ["Median home value", "acs_median_home_value"],
                            ["Median income", "acs_median_household_income"],
                            ["Price-to-income", "acs_price_to_income"],
                            ["Vacancy rate", "acs_vacancy_rate"],
                            ["Demand pressure", "demand_pressure"],
                            ["Permitted units (BPS)", "bps_units_total"],
                          ].map(([lbl, code]) => {
                            const o = selectedObs(code);
                            if (!o && code === "bps_units_total") return null;
                            return (
                              <div key={code} className="flex justify-between gap-2 border-b border-line/50 py-0.5">
                                <dt className="text-ink-2">{lbl}</dt>
                                <dd className="font-medium tabular text-ink">{o ? formatValue(o.value, o.unit) : "—"}</dd>
                              </div>
                            );
                          })}
                          {selectedSignals.data?.data.home_price_momentum && (
                            <div className="flex justify-between gap-2 border-b border-line/50 py-0.5">
                              <dt className="text-ink-2">4Q HPI momentum</dt>
                              <dd className="font-medium tabular text-ink">
                                {formatGrowth(selectedSignals.data.data.home_price_momentum.four_quarter_change)}
                              </dd>
                            </div>
                          )}
                        </dl>
                      )}

                      {sel.geo.type === "state" && (
                        <button
                          type="button"
                          className="btn-terminal w-full justify-center"
                          onClick={() => sel.update({ map_geo: "county", state: sel.geo!.id, product: null })}
                        >
                          Drill down to counties in this state →
                        </button>
                      )}
                      {selectedGeoDetail.data?.data.metros && selectedGeoDetail.data.data.metros.length > 0 && (
                        <div className="border-t border-line pt-2">
                          <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-2">Parent Metro (CBSA)</span>
                          <ul className="mt-1 space-y-1">
                            {selectedGeoDetail.data.data.metros.slice(0, 2).map((m) => (
                              <li key={`${m.cbsa}-${m.geo_vintage}`}>
                                <button
                                  type="button"
                                  className="text-left text-accent underline"
                                  onClick={() => sel.update({ map_geo: "metro", geo: `metro:${m.cbsa}`, state: null, product: null })}
                                >
                                  {m.cbsa_title}
                                </button>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {selectedGeoDetail.data?.data.members && selectedGeoDetail.data.data.members.length > 0 && (
                        <div className="border-t border-line pt-2">
                          <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-2">
                            Member Counties ({selectedGeoDetail.data.data.members.length})
                          </span>
                          <div className="mt-1 flex max-h-24 flex-wrap gap-1 overflow-auto">
                            {selectedGeoDetail.data.data.members.slice(0, 10).map((c) => (
                              <button
                                key={`${c.county}-${c.geo_vintage}`}
                                type="button"
                                className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] text-accent hover:border-accent"
                                onClick={() => sel.update({ map_geo: "county", geo: `county:${c.county}`, state: c.county.slice(0, 2), product: null })}
                              >
                                {c.county}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}

                      <div className="flex flex-wrap gap-2 border-t border-line pt-2">
                        <Link href={sel.href("/explore/")} className="btn-terminal flex-1 justify-center">
                          Open profile
                        </Link>
                        <button
                          type="button"
                          className="btn-terminal"
                          onClick={() =>
                            ws.toggleWatchlist(
                              geoKey(sel.geo!),
                              selectedGeoDetail.data?.data.vintages[0]?.name ?? names.get(sel.geo!.id) ?? sel.geo!.id,
                            )
                          }
                        >
                          {ws.isWatched(geoKey(sel.geo)) ? "★ Watched" : "☆ Watch"}
                        </button>
                        {!benchmark || benchmark === geoKey(sel.geo) ? (
                          <button
                            type="button"
                            className="btn-terminal"
                            onClick={() => setBenchmark(geoKey(sel.geo!))}
                          >
                            Pin to compare
                          </button>
                        ) : (
                          <Link
                            href={sel.href("/compare/", { geos: `${benchmark},${geoKey(sel.geo)}` })}
                            className="btn-terminal text-accent"
                          >
                            Compare vs pinned
                          </Link>
                        )}
                      </div>
                      <div className="flex flex-wrap gap-2 text-[11px]">
                        <Link href={sel.href("/screener/")} className="text-accent underline">
                          Open in Screener →
                        </Link>
                        <Link href={sel.href("/reports/", { geos: geoKey(sel.geo) })} className="text-accent underline">
                          Build Report →
                        </Link>
                      </div>
                    </section>
                  )}
                </aside>
              </div>

              <details className="panel p-3" open={tableOpen} onToggle={(e) => setTableOpen(e.currentTarget.open)}>
                <summary className="cursor-pointer text-sm font-semibold text-ink">
                  Table view ({sortedRows.length.toLocaleString()} {stateFilter ? `in state ${stateFilter} / ${d.values.length.toLocaleString()} total` : "rows"})
                </summary>
                {tableOpen && (
                  <>
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="search"
                          placeholder="Filter by geography name or FIPS/CBSA…"
                          aria-label="Filter map table"
                          className="control-input w-64"
                          value={tableQuery}
                          onChange={(e) => setTableQuery(e.target.value)}
                        />
                        <select aria-label="Sort map table" className="control-input" value={sortBy} onChange={(e) => setSortBy(e.target.value as typeof sortBy)}>
                          <option value="value_desc">Highest value first</option>
                          <option value="value_asc">Lowest value first</option>
                          <option value="name">Alphabetical</option>
                        </select>
                      </div>
                    </div>
                    <div className="mt-2 rounded border border-line">
                      <VirtualTable
                        rows={sortedRows}
                        rowKey={(v) => v.geo_id}
                        maxHeight={380}
                        virtualizeThreshold={80}
                        caption="Map values accessible table"
                        columns={[
                          {
                            key: "name",
                            header: "Geography",
                            render: (v) => (
                              <button type="button" className="text-left text-accent underline" onClick={() => sel.update({ geo: `${geoType}:${v.geo_id}` })}>
                                {names.get(v.geo_id) ?? v.geo_id}
                              </button>
                            ),
                          },
                          {
                            key: "geo_id",
                            header: "GEOID",
                            className: "font-mono text-xs",
                            render: (v) => v.geo_id,
                          },
                          {
                            key: "vintage",
                            header: "Vintage",
                            className: "font-mono text-[11px] text-ink-2",
                            render: (v) => v.geo_vintage,
                          },
                          {
                            key: "val",
                            header: "Value",
                            className: "num",
                            render: (v) =>
                              v.value === null ? (
                                <span title={missingReasonText(v.missing_reason)}>Unavailable</span>
                              ) : (
                                formatObservationValue(v.value, v.unit, undefined, d.metric)
                              ),
                          },
                          {
                            key: "moe",
                            header: "MOE (90%)",
                            className: "num",
                            render: (v) => formatMoe(v.moe, v.unit) ?? "—",
                          },
                          {
                            key: "rel",
                            header: "Reliability",
                            render: (v) => <ReliabilityBadge grade={v.reliability} />,
                          },
                        ]}
                      />
                    </div>
                  </>
                )}
              </details>
              <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} excludedUndated={env.excluded_undated_releases} />
            </div>
          );
        }}
      </Async>
    </div>
  );
}
