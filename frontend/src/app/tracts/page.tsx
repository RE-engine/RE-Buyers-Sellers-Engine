"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { LineChart } from "@/components/LineChart";
import { MetricCard, ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { VirtualTable } from "@/components/VirtualTable";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatMoe, formatObservationValue, GEO_TYPE_LABEL, reliabilityOf } from "@/lib/format";
import { CT_LEGACY_COUNTIES, CT_PLANNING_REGIONS, US_STATE_NAMES } from "@/lib/geoHierarchy";
import { parseExtendedGeo, useSelection } from "@/lib/selection";
import {
  PERMIT_OFFICE_METRICS,
  SMALL_AREA_CORE_METRICS,
  TRACT_FHFA_UAD_METRICS,
  filterSmallAreaByAsOf,
  smallAreaLatestToObservation,
  smallAreaSeriesToSegments,
} from "@/lib/smallAreas";
import { useWorkspace } from "@/lib/workspace";
import { apiUrl, useApi } from "@/services/api";
import type {
  Envelope,
  Observation,
  Profile,
  Rankings,
  SmallAreaDetail,
  SmallAreaGeoHit,
  SmallAreaGeoType,
  SmallAreaRankingsData,
  SmallAreaSeriesRow,
  SmallAreaTypeInfo,
} from "@/types/api";

type SmallExplorerType = "tract" | "block_group" | "micro" | "county_subdivision" | "place" | "permit_office";

const SMALL_TYPE_OPTIONS: { type: SmallExplorerType; label: string }[] = [
  { type: "tract", label: "Census tract" },
  { type: "block_group", label: "Block group" },
  { type: "micro", label: "Micropolitan area" },
  { type: "county_subdivision", label: "Town / township" },
  { type: "place", label: "City / place" },
  { type: "permit_office", label: "Permit office (BPS)" },
];

export default function CensusTractsPage() {
  const sel = useSelection();
  const ws = useWorkspace();
  const metrics = useMetrics();

  const urlGeo = parseExtendedGeo(sel.get("geo"));
  const urlSmallType = sel.get("small_type");
  const isExplorerType = (t: string | null | undefined): t is SmallExplorerType =>
    t === "tract" || t === "block_group" || t === "micro" || t === "county_subdivision" || t === "place" || t === "permit_office";

  const initialType: SmallExplorerType = isExplorerType(urlGeo?.type)
    ? urlGeo.type
    : isExplorerType(urlSmallType)
      ? urlSmallType
      : "tract";

  const initialId = urlGeo && isExplorerType(urlGeo.type) ? urlGeo.id : null;

  const [smallType, setSmallType] = useState<SmallExplorerType>(initialType);
  const [stateFips, setStateFips] = useState(
    initialId && initialId.length >= 2 && initialType !== "micro"
      ? initialId.slice(0, 2)
      : sel.geo?.type === "county"
        ? sel.geo.id.slice(0, 2)
        : sel.geo?.type === "state"
          ? sel.geo.id
          : "48",
  );
  const [countyFips, setCountyFips] = useState(
    sel.geo?.type === "county" ? sel.geo.id : "",
  );
  const [vintageFilter, setVintageFilter] = useState(
    initialType === "tract" || initialType === "block_group" ? "census2020" : "",
  );
  const [areaQuery, setAreaQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(initialId);
  const [showUnreliable, setShowUnreliable] = useState(false);
  const [seriesMetric, setSeriesMetric] = useState(
    initialType === "permit_office" ? "bps_units_total" : "acs_median_home_value",
  );
  const [rankingMetric, setRankingMetric] = useState(
    initialType === "permit_office" ? "bps_units_total" : "acs_median_home_value",
  );
  const [rankingOrder, setRankingOrder] = useState<"desc" | "asc">("desc");

  const countyAllowed =
    smallType === "tract" ||
    smallType === "block_group" ||
    smallType === "county_subdivision" ||
    smallType === "permit_office";

  const typesState = useApi<Envelope<SmallAreaTypeInfo[]>>(apiUrl("/small-areas/types", { snapshot_id: sel.snapshot }));
  const notBuilt = typesState.error?.status === 409;
  const activeTypeInfo = useMemo(
    () => typesState.data?.data.find((t) => t.geo_type === smallType) ?? null,
    [typesState.data, smallType],
  );

  // Fetch all counties in the chosen state cleanly via /rankings (up to 300 covers every US state incl. TX 254 counties)
  const stateCounties = useApi<Envelope<Rankings>>(
    countyAllowed && stateFips
      ? apiUrl("/rankings", {
          metric: "acs_population",
          geo_type: "county",
          state: stateFips,
          include_unreliable: true,
          limit: 300,
          ...sel.apiParams,
        })
      : null,
  );

  const searchState = useApi<Envelope<SmallAreaGeoHit[]>>(
    !notBuilt
      ? apiUrl("/small-areas/geographies", {
          geo_type: smallType,
          q: areaQuery.trim().length >= 2 ? areaQuery.trim() : undefined,
          state: smallType === "micro" ? stateFips || undefined : stateFips,
          county: countyAllowed && countyFips ? countyFips : undefined,
          vintage: vintageFilter || undefined,
          limit: 100,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const detailState = useApi<Envelope<SmallAreaDetail>>(
    !notBuilt && selectedId
      ? apiUrl(`/small-areas/${smallType}/${selectedId}`, {
          vintage: vintageFilter || undefined,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const activeMeta = detailState.data?.data.vintages?.[0] ?? null;

  const seriesState = useApi<Envelope<SmallAreaSeriesRow[]>>(
    !notBuilt && selectedId && seriesMetric
      ? apiUrl(`/small-areas/${smallType}/${selectedId}/series`, {
          metric: seriesMetric,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const nearState = useApi<Envelope<SmallAreaGeoHit[]>>(
    !notBuilt && activeMeta?.lat != null && activeMeta?.lon != null
      ? apiUrl("/small-areas/near", {
          geo_type: smallType,
          lat: activeMeta.lat,
          lon: activeMeta.lon,
          radius_miles: smallType === "micro" ? 45 : 10,
          limit: 20,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const rankingsState = useApi<Envelope<SmallAreaRankingsData>>(
    !notBuilt
      ? apiUrl("/small-areas/rankings", {
          geo_type: smallType,
          metric: rankingMetric,
          state: stateFips || undefined,
          county: countyAllowed && countyFips ? countyFips : undefined,
          vintage: vintageFilter || undefined,
          include_unreliable: showUnreliable,
          order: rankingOrder,
          limit: 50,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const countyProfile = useApi<Envelope<Profile>>(
    countyFips && /^\d{5}$/.test(countyFips) ? apiUrl(`/geographies/county/${countyFips}/profile`, sel.apiParams) : null,
  );

  const countyObs = useMemo(() => (countyProfile.data ? Object.values(countyProfile.data.data).flat() : []), [countyProfile.data]);
  const seriesAsOf = useMemo(
    () => (seriesState.data ? filterSmallAreaByAsOf(seriesState.data.data, sel.asOf) : { visible: [], excludedCount: 0, undatedCount: 0 }),
    [seriesState.data, sel.asOf],
  );
  const seriesSegments = useMemo(
    () => smallAreaSeriesToSegments(seriesAsOf.visible, ""),
    [seriesAsOf.visible],
  );

  const availableMetrics = useMemo(() => {
    if (smallType === "permit_office") return PERMIT_OFFICE_METRICS;
    if (smallType === "tract") return [...SMALL_AREA_CORE_METRICS, ...TRACT_FHFA_UAD_METRICS];
    return SMALL_AREA_CORE_METRICS;
  }, [smallType]);

  const switchSmallType = (next: SmallExplorerType) => {
    setSmallType(next);
    setSelectedId(null);
    setAreaQuery("");
    if (next === "place" || next === "micro") setCountyFips("");
    setVintageFilter(next === "tract" || next === "block_group" ? "census2020" : "");
    const nextDef = next === "permit_office" ? "bps_units_total" : "acs_median_home_value";
    setSeriesMetric(nextDef);
    setRankingMetric(nextDef);
    sel.update({ small_type: next });
  };

  const selectArea = (id: string) => {
    setSelectedId(id);
    sel.update({ small_type: smallType, geo: `${smallType}:${id}` });
  };

  const activeWatchKey = selectedId ? `${smallType}:${selectedId}` : null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Small-Area Explorer: Tracts, Block Groups, Micro, Towns &amp; Permits</h1>
          <p className="text-xs text-ink-2">
            Scoped multi-vintage small-area intelligence across Census tracts (2020 &amp; 2010), block groups, micropolitan areas, towns, places, and
            BPS permit-issuing jurisdictions.
          </p>
        </div>
        <span
          className={`rounded border px-2 py-0.5 text-xs font-semibold ${
            notBuilt ? "border-warn/50 bg-warn-soft text-warn" : "border-good/50 bg-good-soft text-good"
          }`}
        >
          {notBuilt ? "Not available in this snapshot (v6+ required)" : `${GEO_TYPE_LABEL[smallType]} Live`}
        </span>
      </div>

      <Notice kind="warning" title="Vintage Separation, Statistical Reliability & Fair-Housing Safeguards">
        <strong>2010 and 2020 Census tracts/block groups represent different boundaries and are never spliced together.</strong> Small-area ACS
        estimates carry Margins of Error; values with <code>CV &gt; 30%</code> are suppressed unless enabled. Fair-housing guardrail: all small-area
        metrics are aggregate market indicators only and must never be used for protected-class targeting or market steering.
      </Notice>

      {sel.asOf && (
        <Notice kind="warning" title={`Historical as-of limit active (${sel.asOf}) — Small-Area Route Limitation`}>
          <code>/api/v1/small-areas/*</code> search, proximity, rankings, and CSV export endpoints do not support server-side <code>as_of</code>{" "}
          filtering and show latest snapshot entries. Selected small-area profiles and time-series charts below{" "}
          <strong>are filtered client-side</strong> to exclude undated rows (<code>available_from = null</code>) and post-cutoff releases.
        </Notice>
      )}

      {stateFips === "09" && (
        <Notice kind="info" title="Connecticut Legacy Counties (09001–09015) vs. Planning Regions (09110–09190)">
          Connecticut replaced its 8 legacy counties with 9 Councils of Governments Planning Regions in 2022–2024 ACS releases. Within{" "}
          <code>census2020</code> small-area records, 2020–2021 releases carry legacy codes (<code>09001–09015</code>) while 2022+ releases use{" "}
          <code>09110–09190</code>. Never splice series across the two boundary systems.
        </Notice>
      )}

      {/* Small-Area Level Switcher with Live Universe Counts */}
      <section className="panel p-3 space-y-2" aria-label="Small-area geography level selector">
        <div className="flex flex-wrap gap-2">
          {SMALL_TYPE_OPTIONS.map((opt) => {
            const info = typesState.data?.data.find((t) => t.geo_type === opt.type);
            const countSummary = info?.vintages
              .slice(0, 2)
              .map((v) => `${v.geo_vintage}: ${v.geographies.toLocaleString()}`)
              .join(" · ");
            return (
              <button
                key={opt.type}
                type="button"
                aria-pressed={smallType === opt.type}
                onClick={() => switchSmallType(opt.type)}
                className={`rounded border px-2.5 py-1.5 text-left text-xs transition-colors ${
                  smallType === opt.type ? "border-accent bg-accent-soft font-semibold text-ink" : "border-line bg-surface-2 text-ink-2 hover:text-ink"
                }`}
              >
                <span className="block">{opt.label}</span>
                {countSummary && <span className="block font-mono text-[10px] text-ink-2">{countSummary}</span>}
              </button>
            );
          })}
        </div>
        {activeTypeInfo && <p className="text-xs text-ink-2">{activeTypeInfo.description}</p>}
      </section>

      {selectedId && (
        <div className="panel flex flex-wrap items-center justify-between gap-2 px-3 py-2">
          <GeoBreadcrumbs
            geoType={smallType as SmallAreaGeoType}
            geoId={selectedId}
            geoName={activeMeta?.name ?? `${GEO_TYPE_LABEL[smallType]} ${selectedId}`}
            geoVintage={activeMeta?.geo_vintage}
          />
          {activeWatchKey && (
            <button
              type="button"
              className="btn-terminal py-0.5 text-xs"
              onClick={() => ws.toggleWatchlist(activeWatchKey, activeMeta?.name ?? `${GEO_TYPE_LABEL[smallType]} ${selectedId}`)}
            >
              {ws.isWatched(activeWatchKey) ? "★ Remove from Watchlist" : "☆ Add to Watchlist"}
            </button>
          )}
        </div>
      )}

      {/* Scoped State -> County -> Vintage -> GEOID Controls */}
      <section className="panel p-4 space-y-3" aria-label="Scoped small-area search controls">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            1. State Scope
            <select
              className="control-input max-w-full min-w-0"
              value={stateFips}
              onChange={(e) => {
                setStateFips(e.target.value);
                setCountyFips("");
                setSelectedId(null);
              }}
            >
              {Object.entries(US_STATE_NAMES)
                .sort((a, b) => a[1].localeCompare(b[1]))
                .map(([fips, name]) => (
                  <option key={fips} value={fips}>
                    {name} ({fips})
                  </option>
                ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            2. County Filter {countyAllowed ? "(Optional)" : "(Not Nested)"}
            <select
              className="control-input max-w-full min-w-0"
              disabled={!countyAllowed}
              value={countyFips}
              onChange={(e) => {
                setCountyFips(e.target.value);
                setSelectedId(null);
              }}
            >
              <option value="">All counties in state</option>
              {stateFips === "09" ? (
                <>
                  <optgroup label="Current Planning Regions (2022+)">
                    {Object.entries(CT_PLANNING_REGIONS).map(([code, lbl]) => (
                      <option key={code} value={code}>
                        {lbl} ({code})
                      </option>
                    ))}
                  </optgroup>
                  <optgroup label="Legacy Counties (pre-2022)">
                    {Object.entries(CT_LEGACY_COUNTIES).map(([code, lbl]) => (
                      <option key={code} value={code}>
                        {lbl} ({code})
                      </option>
                    ))}
                  </optgroup>
                </>
              ) : (
                (stateCounties.data?.data.rows ?? []).map((c) => (
                  <option key={c.geo_id} value={c.geo_id}>
                    {c.name ?? c.geo_id} ({c.geo_id})
                  </option>
                ))
              )}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            3. Geography Vintage
            <select
              className="control-input max-w-full min-w-0"
              value={vintageFilter}
              onChange={(e) => setVintageFilter(e.target.value)}
            >
              <option value="">All held vintages</option>
              {(activeTypeInfo?.vintages ?? []).map((v) => (
                <option key={v.geo_vintage} value={v.geo_vintage}>
                  {v.geo_vintage} ({v.geographies.toLocaleString()})
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            4. GEOID Prefix / Name Filter
            <input
              type="search"
              placeholder="GEOID or name (≥2 chars)…"
              className="control-input tabular"
              value={areaQuery}
              onChange={(e) => setAreaQuery(e.target.value)}
            />
          </label>

          <label className="flex items-center gap-2 pt-5 text-xs text-ink-2">
            <input type="checkbox" checked={showUnreliable} onChange={(e) => setShowUnreliable(e.target.checked)} />
            Show CV &gt; 30% unreliable estimates
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-2">
          <span>Quick regional presets:</span>
          <button
            type="button"
            className="btn-terminal py-0.5 text-[11px]"
            onClick={() => {
              setStateFips("02");
              setCountyFips("02020");
              setSelectedId(null);
            }}
          >
            Anchorage Municipality AK (02020)
          </button>
          <button
            type="button"
            className="btn-terminal py-0.5 text-[11px]"
            onClick={() => {
              setStateFips("15");
              setCountyFips("15003");
              setSelectedId(null);
            }}
          >
            Honolulu County HI (15003)
          </button>
          <button
            type="button"
            className="btn-terminal py-0.5 text-[11px]"
            onClick={() => {
              setStateFips("48");
              setCountyFips("48453");
              setSelectedId(null);
            }}
          >
            Travis County TX (48453)
          </button>
          <button
            type="button"
            className="btn-terminal py-0.5 text-[11px]"
            onClick={() => {
              setStateFips("36");
              setCountyFips("36061");
              setSelectedId(null);
            }}
          >
            New York County NY (36061)
          </button>
        </div>
      </section>

      {notBuilt ? (
        <Notice kind="warning" title="Small-area store not built in this snapshot">
          The connected backend snapshot returned <code>409 small_area_not_built</code> (transform v6+ required). Switch to build-v8 or inspect{" "}
          <Link href={sel.href("/coverage/")} className="underline">
            Coverage Registry
          </Link>
          .
        </Notice>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
          {/* Left Column: Scoped Results & Nearby Areas */}
          <aside className="space-y-4">
            <section className="panel overflow-hidden" aria-label="Matched small areas">
              <div className="panel-header">
                <h2 className="panel-title">
                  Matched {GEO_TYPE_LABEL[smallType]} ({searchState.data?.page?.total?.toLocaleString() ?? "0"})
                </h2>
                <span className="text-[10px] text-ink-2">Page size 100</span>
              </div>
              <VirtualTable
                rows={searchState.data?.data ?? []}
                rowKey={(r) => `${r.geo_id}-${r.geo_vintage}`}
                maxHeight={360}
                columns={[
                  {
                    key: "area",
                    header: "Area Name",
                    render: (r) => (
                      <button type="button" className="text-left text-accent underline text-xs" onClick={() => selectArea(r.geo_id)}>
                        {r.name ?? r.geo_id}
                        <span className="block font-mono text-[10px] text-ink-2">{r.geo_vintage}</span>
                      </button>
                    ),
                  },
                  { key: "id", header: "GEOID", className: "font-mono text-[11px]", render: (r) => r.geo_id },
                ]}
              />
            </section>

            {nearState.data && nearState.data.data.length > 0 && (
              <section className="panel overflow-hidden" aria-label="Nearby comparison areas">
                <div className="panel-header">
                  <h2 className="panel-title">Nearby Within {smallType === "micro" ? "45" : "10"} Miles</h2>
                </div>
                <VirtualTable
                  rows={nearState.data.data}
                  rowKey={(r) => `${r.geo_id}-${r.geo_vintage}-near`}
                  maxHeight={240}
                  columns={[
                    {
                      key: "name",
                      header: "Area",
                      render: (r) => (
                        <button type="button" className="text-left text-xs text-accent underline" onClick={() => selectArea(r.geo_id)}>
                          {r.name ?? r.geo_id}
                        </button>
                      ),
                    },
                    {
                      key: "miles",
                      header: "Miles",
                      className: "num",
                      render: (r) => <span className="tabular text-xs">{r.miles !== undefined ? `${r.miles.toFixed(1)} mi` : "—"}</span>,
                    },
                  ]}
                />
              </section>
            )}
          </aside>

          {/* Right Column: Profile + Chart + Parent County Context */}
          <section className="space-y-4">
            {selectedId ? (
              <Async state={detailState} empty="No small-area observations available.">
                {(env) => {
                  const detail = env.data;
                  const meta = detail.vintages[0];
                  const baseObs: Observation[] = detail.latest
                    .filter((item) => item.category === "")
                    .map((item) => smallAreaLatestToObservation(smallType, detail.geo_id, meta?.name ?? null, item));
                  const asOfResult = filterSmallAreaByAsOf(baseObs, sel.asOf);
                  const latestObs = asOfResult.visible;
                  const unreliableCount = latestObs.filter((o) => reliabilityOf(o.quality_flags, o.value, o.moe) === "unreliable").length;
                  const shown = showUnreliable
                    ? latestObs
                    : latestObs.filter((o) => reliabilityOf(o.quality_flags, o.value, o.moe) !== "unreliable");
                  const hiddenCount = latestObs.length - shown.length;

                  return (
                    <div className="space-y-4">
                      {(asOfResult.excludedCount > 0 || asOfResult.undatedCount > 0 || seriesAsOf.undatedCount > 0) && (
                        <Notice kind="info" title="Publication-date & point-in-time disclosures">
                          {asOfResult.undatedCount + seriesAsOf.undatedCount > 0 && (
                            <span>
                              {asOfResult.undatedCount} latest metric(s){seriesAsOf.undatedCount > 0 ? ` and ${seriesAsOf.undatedCount} historical point(s)` : ""} carry{" "}
                              <code>available_from = null</code> (no verified source publication date, e.g. FHFA tract HPI) and are excluded under any strict as-of cutoff.{" "}
                            </span>
                          )}
                          {asOfResult.excludedCount > 0 && (
                            <span>
                              Excluded <strong>{asOfResult.excludedCount}</strong> undated or post-{sel.asOf} small-area estimate(s) client-side.
                            </span>
                          )}
                        </Notice>
                      )}
                      {unreliableCount > 0 && (
                        <Notice kind="warning" title={`Small-area reliability alert: ${unreliableCount} CV > 30% indicator(s)`}>
                          {showUnreliable
                            ? `${unreliableCount} estimate(s) in this ${GEO_TYPE_LABEL[smallType].toLowerCase()} exceed 30% Coefficient of Variation and remain visibly flagged.`
                            : `${unreliableCount} estimate(s) in this ${GEO_TYPE_LABEL[smallType].toLowerCase()} exceed 30% CV and are hidden by default (up to ~45% of block groups and ~43% of 2020 tracts nationwide carry CV > 30%).`}
                        </Notice>
                      )}
                      <section className="panel p-4 space-y-2" aria-label="Selected small area metadata">
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <div>
                            <h2 className="panel-title">{meta?.name ?? `${GEO_TYPE_LABEL[smallType]} ${detail.geo_id}`}</h2>
                            <p className="text-xs text-ink-2">
                              GEOID <code className="font-mono">{detail.geo_id}</code> · Vintages:{" "}
                              {detail.vintages.map((v) => v.geo_vintage).join(", ")}
                              {meta?.aland_sqmi != null && ` · Land area: ${meta.aland_sqmi.toFixed(2)} sq mi`}
                            </p>
                          </div>
                          <div className="flex flex-wrap gap-2">
                            <a
                              href={apiUrl("/small-areas/export.csv", {
                                geo_type: smallType,
                                metric: seriesMetric,
                                state: stateFips,
                                county: countyAllowed && countyFips ? countyFips : undefined,
                                vintage: vintageFilter || undefined,
                                snapshot_id: env.snapshot_id,
                              })}
                              className={`btn-terminal py-1 text-xs ${sel.asOf ? "border-warn/60 text-warn" : ""}`}
                              title={sel.asOf ? `Server /small-areas/export.csv does not filter by as_of=${sel.asOf}` : undefined}
                              download
                            >
                              {sel.asOf ? `Export Snapshot CSV (ignores as_of)` : `Export Scoped CSV (${GEO_TYPE_LABEL[smallType]})`}
                            </a>
                            <button
                              type="button"
                              className="btn-terminal py-1 text-xs"
                              onClick={() => {
                                const csv = buildCsv(
                                  ["geo_type", "geo_id", "geo_vintage", "metric_code", "metric_name", "value", "moe", "unit", "period", "release_id", "available_from"],
                                  shown.map((o) => [
                                    smallType,
                                    detail.geo_id,
                                    o.geo_vintage,
                                    o.metric_code,
                                    metrics.name(o.metric_code),
                                    o.value,
                                    o.moe,
                                    o.unit,
                                    o.period_label,
                                    o.release_id,
                                    o.available_from ?? "",
                                  ]),
                                  { snapshotId: env.snapshot_id, asOf: sel.asOf, disclaimer: `${smallType}_profile_export`, attribution: env.attribution },
                                );
                                downloadCsv(`${smallType}-${detail.geo_id}-${env.snapshot_id}.csv`, csv);
                              }}
                            >
                              Export Profile CSV
                            </button>
                          </div>
                        </div>

                        {detail.members && detail.members.length > 0 && (
                          <p className="border-t border-line pt-2 text-xs text-ink-2">
                            <strong className="text-ink">Member counties: </strong>
                            {detail.members.map((m) => `${m.county} (${m.role})`).join(" · ")}
                          </p>
                        )}

                        {detail.overlaps.length > 0 && (
                          <p className="border-t border-line pt-2 text-xs text-ink-2">
                            <strong className="text-ink">Relationships / Overlaps: </strong>
                            {detail.overlaps
                              .slice(0, 6)
                              .map((ov) => `${ov.to_type} ${ov.to_id}${ov.share_of_from_land != null ? ` (${(ov.share_of_from_land * 100).toFixed(1)}%)` : ""}`)
                              .join(" · ")}
                          </p>
                        )}
                      </section>

                      <p className="text-xs text-ink-2">
                        Showing {shown.length} indicators across held vintages
                        {hiddenCount > 0 && ` (${hiddenCount} excluded with CV > 30%)`}.
                      </p>

                      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        {shown.map((o) => (
                          <MetricCard
                            key={`${o.metric_code}-${o.geo_vintage}-${o.product}`}
                            obs={o}
                            name={`${metrics.name(o.metric_code)} (${o.geo_vintage})`}
                            caveat={metrics.byCode[o.metric_code]?.caveat}
                          />
                        ))}
                      </div>

                      <section className="panel p-4 space-y-3" aria-label="Historical time series">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h2 className="panel-title">Historical Trend ({metrics.name(seriesMetric)}) — Un-spliced by Vintage</h2>
                          <select
                            aria-label="Small-area chart metric"
                            className="control-input py-1 max-w-[min(20rem,100%)]"
                            value={seriesMetric}
                            onChange={(e) => setSeriesMetric(e.target.value)}
                          >
                            {availableMetrics.map((m) => (
                              <option key={m} value={m}>
                                {metrics.name(m)}
                              </option>
                            ))}
                          </select>
                        </div>
                        {seriesSegments.length > 0 ? (
                          <LineChart
                            segments={seriesSegments}
                            unit={seriesSegments[0]?.unit ?? "USD"}
                            title={`${metrics.name(seriesMetric)} — ${detail.geo_id}`}
                          />
                        ) : (
                          <p className="text-xs text-ink-2">No historical series published for {seriesMetric} in this area.</p>
                        )}
                      </section>

                      <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                    </div>
                  );
                }}
              </Async>
            ) : (
              <section className="panel p-4 space-y-3" aria-label="Select small area">
                <p className="text-xs text-ink-2">
                  Select a {GEO_TYPE_LABEL[smallType].toLowerCase()} from the scoped list on the left to inspect its published indicators,
                  cross-boundary overlaps, nearby comparators, and un-spliced historical trend.
                </p>
                {countyObs.length > 0 && (
                  <div className="space-y-2 border-t border-line pt-3">
                    <p className="text-xs font-semibold text-ink">Parent County Baseline ({countyFips})</p>
                    <div className="overflow-x-auto">
                      <table className="data">
                        <thead>
                          <tr>
                            <th scope="col">Metric</th>
                            <th scope="col" className="num">Value</th>
                            <th scope="col" className="num">MOE (90%)</th>
                            <th scope="col">Reliability</th>
                          </tr>
                        </thead>
                        <tbody>
                          {SMALL_AREA_CORE_METRICS.slice(0, 10).map((code) => {
                            const o = countyObs.find((x) => x.metric_code === code && x.category === "");
                            if (!o) return null;
                            return (
                              <tr key={code}>
                                <td>{metrics.name(code)}</td>
                                <td className="num">{formatObservationValue(o.value, o.unit, o.quality_flags, code)}</td>
                                <td className="num">{formatMoe(o.moe, o.unit) ?? "—"}</td>
                                <td>
                                  <ReliabilityBadge grade={reliabilityOf(o.quality_flags, o.value, o.moe)} />
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </section>
            )}
          </section>
        </div>
      )}

      {/* Scoped Small-Area Rankings */}
      {!notBuilt && (
        <section className="panel overflow-hidden" aria-label="Small-area rankings">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">
                {GEO_TYPE_LABEL[smallType]} Rankings in {US_STATE_NAMES[stateFips] ?? stateFips} — {metrics.name(rankingMetric)}
              </h2>
              <p className="text-[11px] text-ink-2">
                Single-release, single-period rankings. Differences between adjacent ranks are often within the 90% margin of error.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <select
                aria-label="Ranking metric"
                className="control-input py-1 max-w-[min(18rem,100%)]"
                value={rankingMetric}
                onChange={(e) => setRankingMetric(e.target.value)}
              >
                {availableMetrics.map((m) => (
                  <option key={m} value={m}>
                    {metrics.name(m)}
                  </option>
                ))}
              </select>
              <select
                aria-label="Ranking sort order"
                className="control-input py-1"
                value={rankingOrder}
                onChange={(e) => setRankingOrder(e.target.value as "desc" | "asc")}
              >
                <option value="desc">Highest first</option>
                <option value="asc">Lowest first</option>
              </select>
            </div>
          </div>

          <Async state={rankingsState}>
            {(env) => (
              <div className="space-y-2">
                <div className="flex flex-wrap gap-3 border-b border-line bg-surface-2 px-3 py-2 text-xs text-ink-2">
                  <span>
                    Published values: <strong className="text-ink">{env.data.with_value.toLocaleString()}</strong>
                  </span>
                  <span>
                    Excluded unreliable (CV &gt; 30%): <strong className="text-critical">{env.data.excluded_unreliable.toLocaleString()}</strong>
                  </span>
                  <span>
                    Excluded top/bottom-coded: <strong className="text-warn">{env.data.excluded_censored.toLocaleString()}</strong>
                  </span>
                </div>
                <VirtualTable
                  rows={env.data.rows}
                  rowKey={(r) => `${r.rank}-${r.geo_id}-${r.geo_vintage}`}
                  maxHeight={320}
                  columns={[
                    { key: "rank", header: "Rank", className: "num", render: (r) => <span className="font-mono text-xs">{r.rank}</span> },
                    {
                      key: "name",
                      header: GEO_TYPE_LABEL[smallType],
                      render: (r) => (
                        <button type="button" className="text-left text-xs text-accent underline" onClick={() => selectArea(r.geo_id)}>
                          {r.name ?? r.geo_id} <span className="font-mono text-[10px] text-ink-2">({r.geo_vintage})</span>
                        </button>
                      ),
                    },
                    {
                      key: "value",
                      header: "Estimate",
                      className: "num",
                      render: (r) => formatObservationValue(r.value, r.unit ?? metrics.byCode[rankingMetric]?.unit, r.quality_flags, rankingMetric),
                    },
                    {
                      key: "moe",
                      header: "90% MOE",
                      className: "num",
                      render: (r) => formatMoe(r.moe, r.unit ?? metrics.byCode[rankingMetric]?.unit) ?? "—",
                    },
                    { key: "period", header: "Period", render: (r) => <span className="text-xs text-ink-2">{r.period_label}</span> },
                  ]}
                />
              </div>
            )}
          </Async>
        </section>
      )}
    </div>
  );
}
