"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { MetricCard } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { VirtualTable } from "@/components/VirtualTable";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatMoe, formatObservationValue, GEO_TYPE_LABEL, productName } from "@/lib/format";
import { US_STATE_NAMES } from "@/lib/geoHierarchy";
import { parseExtendedGeo, useSelection } from "@/lib/selection";
import {
  SMALL_AREA_CORE_METRICS,
  filterSmallAreaByAsOf,
  smallAreaLatestToObservation,
  smallAreaSeriesToSegments,
  ZIP3_FHFA_METRICS,
  ZIP_FHFA_METRICS,
} from "@/lib/smallAreas";
import { useWorkspace } from "@/lib/workspace";
import { apiUrl, useApi } from "@/services/api";
import type {
  Envelope,
  Observation,
  SmallAreaDetail,
  SmallAreaGeoHit,
  SmallAreaGeoType,
  SmallAreaRankingsData,
  SmallAreaSeriesRow,
  SmallAreaTypeInfo,
} from "@/types/api";

type PostalOrZctaType = "zcta" | "zip" | "zip3";

export default function ZctaIntelligencePage() {
  const sel = useSelection();
  const ws = useWorkspace();
  const metrics = useMetrics();

  const urlGeo = parseExtendedGeo(sel.get("geo"));
  const urlType = sel.get("small_type");
  const initialType: PostalOrZctaType =
    urlGeo?.type === "zip" || urlGeo?.type === "zip3" || urlGeo?.type === "zcta"
      ? urlGeo.type
      : urlType === "zip" || urlType === "zip3"
        ? urlType
        : "zcta";

  const initialId =
    urlGeo && (urlGeo.type === "zcta" || urlGeo.type === "zip" || urlGeo.type === "zip3")
      ? urlGeo.id
      : sel.get("zcta") && /^\d{5}$/.test(sel.get("zcta")!)
        ? sel.get("zcta")!
        : null;

  const [areaType, setAreaType] = useState<PostalOrZctaType>(initialType);
  const [codeInput, setCodeInput] = useState(initialId ?? "");
  const [submittedId, setSubmittedId] = useState<string | null>(initialId);
  const [stateFilter, setStateFilter] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedMetric, setSelectedMetric] = useState(
    initialType === "zip" ? "fhfa_hpi_zip5_index" : initialType === "zip3" ? "fhfa_hpi_zip3_index" : "acs_median_home_value",
  );
  const [rankingMetric, setRankingMetric] = useState(
    initialType === "zip" ? "fhfa_hpi_zip5_index" : initialType === "zip3" ? "fhfa_hpi_zip3_index" : "acs_median_home_value",
  );
  const [rankingOrder, setRankingOrder] = useState<"desc" | "asc">("desc");
  const [includeUnreliable, setIncludeUnreliable] = useState(false);

  const expectedDigits = areaType === "zip3" ? 3 : 5;
  const isValidCode = new RegExp(`^\\d{${expectedDigits}}$`).test(codeInput.trim());

  const typesState = useApi<Envelope<SmallAreaTypeInfo[]>>(apiUrl("/small-areas/types", { snapshot_id: sel.snapshot }));
  const typeNotBuilt = typesState.error?.status === 409;
  const activeTypeInfo = useMemo(
    () => typesState.data?.data.find((t) => t.geo_type === areaType) ?? null,
    [typesState.data, areaType],
  );

  const searchHits = useApi<Envelope<SmallAreaGeoHit[]>>(
    !typeNotBuilt
      ? apiUrl("/small-areas/geographies", {
          geo_type: areaType,
          q: searchQuery.trim().length >= 2 ? searchQuery.trim() : undefined,
          state: stateFilter || undefined,
          limit: 50,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const detailState = useApi<Envelope<SmallAreaDetail>>(
    !typeNotBuilt && submittedId
      ? apiUrl(`/small-areas/${areaType}/${submittedId}`, { snapshot_id: sel.snapshot })
      : null,
  );

  const primaryMeta = detailState.data?.data.vintages?.[0] ?? null;

  const seriesState = useApi<Envelope<SmallAreaSeriesRow[]>>(
    !typeNotBuilt && submittedId && selectedMetric
      ? apiUrl(`/small-areas/${areaType}/${submittedId}/series`, {
          metric: selectedMetric,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const nearState = useApi<Envelope<SmallAreaGeoHit[]>>(
    !typeNotBuilt && primaryMeta?.lat != null && primaryMeta?.lon != null
      ? apiUrl("/small-areas/near", {
          geo_type: areaType,
          lat: primaryMeta.lat,
          lon: primaryMeta.lon,
          radius_miles: areaType === "zip3" ? 50 : 15,
          limit: 20,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const rankingsState = useApi<Envelope<SmallAreaRankingsData>>(
    !typeNotBuilt
      ? apiUrl("/small-areas/rankings", {
          geo_type: areaType,
          metric: rankingMetric,
          state: stateFilter || undefined,
          include_unreliable: includeUnreliable,
          order: rankingOrder,
          limit: 50,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const metricChoices = useMemo(() => {
    if (areaType === "zip") return ZIP_FHFA_METRICS;
    if (areaType === "zip3") return ZIP3_FHFA_METRICS;
    return SMALL_AREA_CORE_METRICS;
  }, [areaType]);

  const seriesAsOf = useMemo(
    () => (seriesState.data ? filterSmallAreaByAsOf(seriesState.data.data, sel.asOf) : { visible: [], excludedCount: 0, undatedCount: 0 }),
    [seriesState.data, sel.asOf],
  );
  const seriesSegments = useMemo(
    () => smallAreaSeriesToSegments(seriesAsOf.visible, ""),
    [seriesAsOf.visible],
  );

  const selectArea = (id: string, nextType: PostalOrZctaType = areaType) => {
    setCodeInput(id);
    setSubmittedId(id);
    sel.update({ small_type: nextType, geo: `${nextType}:${id}`, zcta: nextType === "zcta" ? id : null });
  };

  const switchType = (nextType: PostalOrZctaType) => {
    setAreaType(nextType);
    setSubmittedId(null);
    setCodeInput("");
    const defMetric =
      nextType === "zip" ? "fhfa_hpi_zip5_index" : nextType === "zip3" ? "fhfa_hpi_zip3_index" : "acs_median_home_value";
    setSelectedMetric(defMetric);
    setRankingMetric(defMetric);
    sel.update({ small_type: nextType, zcta: null });
  };

  const activeWatchKey = submittedId ? `${areaType}:${submittedId}` : null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">ZCTA &amp; USPS ZIP Market Intelligence</h1>
          <p className="text-xs text-ink-2">
            Census ZCTA (approximates ZIP code) ACS 5-year estimates and distinct USPS ZIP5 / ZIP3 FHFA House Price Indexes across all 50 states + D.C.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`rounded border px-2 py-0.5 text-xs font-semibold ${
              typeNotBuilt ? "border-warn/50 bg-warn-soft text-warn" : "border-good/50 bg-good-soft text-good"
            }`}
          >
            {typeNotBuilt ? "Not available in this snapshot (v6+ required)" : `${GEO_TYPE_LABEL[areaType]} Live`}
          </span>
        </div>
      </div>

      <Notice kind="warning" title="ZCTA vs. USPS ZIP Code Separation (Never Joined)">
        <strong>ZCTA (approximates ZIP code)</strong> is a Census block-based boundary carrying ACS 5-year estimates across county lines.{" "}
        <strong>ZIP code (USPS, FHFA index only)</strong> and <strong>3-digit ZIP (FHFA)</strong> are USPS mail delivery indexes (
        <code>index_not_price</code>). They represent different universes and are <strong>never joined or aggregated upward to counties</strong>.
      </Notice>

      {sel.asOf && (
        <Notice kind="warning" title={`Historical as-of limit active (${sel.asOf}) — Small-Area Route Limitation`}>
          <code>/api/v1/small-areas/*</code> search, proximity, rankings, and CSV export endpoints do not accept a server-side <code>as_of</code>{" "}
          parameter and therefore show current snapshot rows. Selected ZCTA/ZIP profile indicators and historical charts below{" "}
          <strong>are filtered client-side</strong> by <code>available_from &lt;= {sel.asOf}</code> (excluding undated or later releases).
        </Notice>
      )}

      {/* Type Tabs & Live Universe Counts */}
      <section className="panel p-3 space-y-3" aria-label="Select ZCTA or USPS ZIP layer">
        <div className="flex flex-wrap gap-2">
          {(
            [
              ["zcta", "ZCTA (approximates ZIP code) · ACS 5-year"],
              ["zip", "USPS 5-Digit ZIP · FHFA HPI only"],
              ["zip3", "USPS 3-Digit ZIP · FHFA Quarterly HPI"],
            ] as [PostalOrZctaType, string][]
          ).map(([t, label]) => {
            const info = typesState.data?.data.find((x) => x.geo_type === t);
            const totalAreas = info?.vintages.map((v) => `${v.geo_vintage}: ${v.geographies.toLocaleString()}`).join(" | ");
            return (
              <button
                key={t}
                type="button"
                aria-pressed={areaType === t}
                onClick={() => switchType(t)}
                className={`rounded border px-3 py-1.5 text-left text-xs transition-colors ${
                  areaType === t ? "border-accent bg-accent-soft font-semibold text-ink" : "border-line bg-surface-2 text-ink-2 hover:text-ink"
                }`}
              >
                <span className="block">{label}</span>
                {totalAreas && <span className="block font-mono text-[10px] text-ink-2">{totalAreas}</span>}
              </button>
            );
          })}
        </div>
        {activeTypeInfo && <p className="text-xs text-ink-2">{activeTypeInfo.description}</p>}
      </section>

      {submittedId && (
        <div className="panel flex flex-wrap items-center justify-between gap-2 px-3 py-2">
          <GeoBreadcrumbs
            geoType={areaType as SmallAreaGeoType}
            geoId={submittedId}
            geoName={primaryMeta?.name ?? `${GEO_TYPE_LABEL[areaType]} ${submittedId}`}
          />
          {activeWatchKey && (
            <button
              type="button"
              className="btn-terminal py-0.5 text-xs"
              onClick={() => ws.toggleWatchlist(activeWatchKey, primaryMeta?.name ?? `${GEO_TYPE_LABEL[areaType]} ${submittedId}`)}
            >
              {ws.isWatched(activeWatchKey) ? "★ Remove from Watchlist" : "☆ Add to Watchlist"}
            </button>
          )}
        </div>
      )}

      {/* Search & Regional Lookup Controls */}
      <section className="panel p-4 space-y-3" aria-label="ZCTA and ZIP search controls">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 items-end">
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (isValidCode) selectArea(codeInput.trim());
            }}
          >
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              {expectedDigits}-Digit {areaType === "zcta" ? "ZCTA" : areaType === "zip" ? "USPS ZIP5" : "USPS ZIP3"}
              <input
                type="text"
                inputMode="numeric"
                maxLength={expectedDigits}
                placeholder={areaType === "zip3" ? "e.g. 995, 787, 100" : "e.g. 78701, 99501"}
                className="control-input w-40 tabular"
                value={codeInput}
                onChange={(e) => setCodeInput(e.target.value.replace(/[^\d]/g, "").slice(0, expectedDigits))}
              />
            </label>
            <button type="submit" className="btn-terminal border-accent bg-accent-soft font-semibold" disabled={!isValidCode}>
              Inspect
            </button>
          </form>

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            State Filter (Scope)
            <select className="control-input" value={stateFilter} onChange={(e) => setStateFilter(e.target.value)}>
              <option value="">All U.S. states</option>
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
            Search Prefix / Name (≥2 chars)
            <input
              type="search"
              placeholder="e.g. 995, Anchorage, 968…"
              className="control-input"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </label>

          <label className="flex items-center gap-1.5 pb-1.5 text-xs text-ink-2">
            <input type="checkbox" checked={includeUnreliable} onChange={(e) => setIncludeUnreliable(e.target.checked)} />
            Show CV &gt; 30% unreliable estimates
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-2">
          <span>Regional samples:</span>
          {(areaType === "zip3"
            ? [
                ["995", "Anchorage AK (995)"],
                ["968", "Honolulu HI (968)"],
                ["787", "Austin TX (787)"],
                ["100", "Manhattan NY (100)"],
                ["331", "Miami FL (331)"],
              ]
            : [
                ["99501", "Anchorage AK (99501)"],
                ["96815", "Honolulu HI (96815)"],
                ["78701", "Austin TX (78701)"],
                ["10001", "New York NY (10001)"],
                ["33139", "Miami Beach FL (33139)"],
              ]
          ).map(([code, lbl]) => (
            <button key={code} type="button" className="btn-terminal py-0.5 text-[11px]" onClick={() => selectArea(code)}>
              {lbl}
            </button>
          ))}

          <div className="ml-auto">
            <GeoSearch
              snapshot={sel.snapshot}
              label="Jump to core state/county/metro"
              onSelect={(h) => {
                if (h.geo_type === "state") setStateFilter(h.geo_id);
                else sel.update({ geo: `${h.geo_type}:${h.geo_id}` });
              }}
            />
          </div>
        </div>
      </section>

      {typeNotBuilt ? (
        <Notice kind="warning" title="Small-area store not built in this snapshot">
          This backend snapshot returned <code>409 small_area_not_built</code> (requires transform version 6+). Switch to a build-v8 nationwide
          snapshot or inspect county/state profiles on{" "}
          <Link href={sel.href("/explore/")} className="underline">
            Market Explorer
          </Link>
          .
        </Notice>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[20rem_1fr]">
          {/* Left Rail: Scoped Search Hits + Nearby Areas */}
          <aside className="space-y-4">
            <section className="panel overflow-hidden" aria-label="Matched ZCTAs or ZIPs">
              <div className="panel-header">
                <h2 className="panel-title">Matched Areas ({searchHits.data?.page?.total?.toLocaleString() ?? "0"})</h2>
                <span className="text-[10px] text-ink-2">Showing up to 50</span>
              </div>
              <VirtualTable
                rows={searchHits.data?.data ?? []}
                rowKey={(r) => `${r.geo_id}-${r.geo_vintage}`}
                maxHeight={280}
                virtualizeThreshold={40}
                columns={[
                  {
                    key: "code",
                    header: "Code",
                    render: (r) => (
                      <button type="button" className="font-mono text-xs text-accent underline" onClick={() => selectArea(r.geo_id)}>
                        {r.geo_id}
                      </button>
                    ),
                  },
                  {
                    key: "name",
                    header: "Label / Vintage",
                    render: (r) => (
                      <div className="text-xs">
                        <span>{r.name ?? r.geo_id}</span>
                        <span className="block font-mono text-[10px] text-ink-2">
                          {r.geo_vintage}
                          {r.state_fips ? ` · ST ${r.state_fips}` : ""}
                        </span>
                      </div>
                    ),
                  },
                ]}
              />
            </section>

            {nearState.data && nearState.data.data.length > 0 && (
              <section className="panel overflow-hidden" aria-label="Nearby small areas">
                <div className="panel-header">
                  <h2 className="panel-title">Nearby Within {areaType === "zip3" ? "50" : "15"} Miles</h2>
                </div>
                <VirtualTable
                  rows={nearState.data.data}
                  rowKey={(r) => `${r.geo_id}-${r.geo_vintage}-near`}
                  maxHeight={240}
                  columns={[
                    {
                      key: "code",
                      header: "Area",
                      render: (r) => (
                        <button type="button" className="font-mono text-xs text-accent underline" onClick={() => selectArea(r.geo_id)}>
                          {r.geo_id}
                        </button>
                      ),
                    },
                    {
                      key: "miles",
                      header: "Distance",
                      className: "num",
                      render: (r) => <span className="tabular text-xs">{r.miles !== undefined ? `${r.miles.toFixed(1)} mi` : "—"}</span>,
                    },
                  ]}
                />
              </section>
            )}
          </aside>

          {/* Right Workspace: Selected Area Profile + Un-spliced Chart + Overlaps */}
          <section className="space-y-4">
            {submittedId ? (
              <Async state={detailState} empty={`Select a valid ${GEO_TYPE_LABEL[areaType]} above.`}>
                {(env) => {
                  const detail = env.data;
                  const meta = detail.vintages[0];
                  const baseObs: Observation[] = detail.latest
                    .filter((item) => item.category === "")
                    .map((item) => smallAreaLatestToObservation(areaType, detail.geo_id, meta?.name ?? null, item));
                  const asOfResult = filterSmallAreaByAsOf(baseObs, sel.asOf);
                  const latestObs = asOfResult.visible;
                  const unreliableCount = latestObs.filter((o) => o.quality_flags.includes("cv:unreliable")).length;
                  const shown = includeUnreliable
                    ? latestObs
                    : latestObs.filter((o) => !o.quality_flags.includes("cv:unreliable"));
                  const hiddenCount = latestObs.length - shown.length;

                  return (
                    <div className="space-y-4">
                      {(asOfResult.excludedCount > 0 || asOfResult.undatedCount > 0 || seriesAsOf.undatedCount > 0) && (
                        <Notice kind="info" title="Publication-date & point-in-time disclosures">
                          {asOfResult.undatedCount + seriesAsOf.undatedCount > 0 && (
                            <span>
                              {asOfResult.undatedCount} latest metric(s){seriesAsOf.undatedCount > 0 ? ` and ${seriesAsOf.undatedCount} historical point(s)` : ""} carry{" "}
                              <code>available_from = null</code> (no verified source publication date, such as FHFA ZIP3/tract releases) and are excluded under any strict as-of cutoff.{" "}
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
                          {includeUnreliable
                            ? `${unreliableCount} estimate(s) for this area exceed 30% Coefficient of Variation and remain visibly flagged.`
                            : `${unreliableCount} estimate(s) for this area have CV > 30% and are hidden by default to avoid small-sample noise.`}
                        </Notice>
                      )}
                      <section className="panel p-4 space-y-2" aria-label="Area metadata and overlaps">
                        <div className="flex flex-wrap items-baseline justify-between gap-2">
                          <div>
                            <h2 className="panel-title">
                              {meta?.name ?? `${GEO_TYPE_LABEL[areaType]} ${detail.geo_id}`}
                            </h2>
                            <p className="text-xs text-ink-2">
                              GEOID <code className="font-mono">{detail.geo_id}</code> · Vintages:{" "}
                              {detail.vintages.map((v) => v.geo_vintage).join(", ")}
                              {meta?.aland_sqmi != null && ` · Land area: ${meta.aland_sqmi.toFixed(2)} sq mi`}
                              {meta?.lat != null && meta?.lon != null && ` · Internal pt: ${meta.lat.toFixed(3)}, ${meta.lon.toFixed(3)}`}
                            </p>
                          </div>
                          <div className="flex flex-wrap gap-2">
                            <a
                              href={apiUrl("/small-areas/export.csv", {
                                geo_type: areaType,
                                metric: selectedMetric,
                                state: stateFilter || meta?.state_fips || undefined,
                                snapshot_id: env.snapshot_id,
                              })}
                              className={`btn-terminal py-1 text-xs ${sel.asOf ? "border-warn/60 text-warn" : ""}`}
                              title={sel.asOf ? `Server /small-areas/export.csv does not filter by as_of=${sel.asOf}` : undefined}
                              download
                            >
                              {sel.asOf ? "Download Snapshot CSV (ignores as_of)" : "Download Small-Area CSV"}
                            </a>
                            <button
                              type="button"
                              className="btn-terminal py-1 text-xs"
                              onClick={() => {
                                const csv = buildCsv(
                                  ["geo_type", "geo_id", "geo_vintage", "metric_code", "metric_name", "value", "moe", "unit", "period", "release_id", "available_from"],
                                  shown.map((o) => [
                                    areaType,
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
                                  { snapshotId: env.snapshot_id, asOf: sel.asOf, disclaimer: `${areaType}_profile_export`, attribution: env.attribution },
                                );
                                downloadCsv(`${areaType}-${detail.geo_id}-${env.snapshot_id}.csv`, csv);
                              }}
                            >
                              Export Profile CSV
                            </button>
                          </div>
                        </div>

                        {detail.overlaps.length > 0 && (
                          <div className="border-t border-line pt-2 text-xs">
                            <span className="font-semibold text-ink">Cross-boundary overlaps: </span>
                            <span className="text-ink-2">
                              {detail.overlaps.slice(0, 6).map((ov, idx) => (
                                <span key={`${ov.to_type}-${ov.to_id}-${idx}`}>
                                  {idx > 0 && " · "}
                                  {ov.to_type} <code>{ov.to_id}</code>
                                  {ov.share_of_from_land != null ? ` (${(ov.share_of_from_land * 100).toFixed(1)}% land)` : ""}
                                </span>
                              ))}
                            </span>
                          </div>
                        )}
                      </section>

                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-2">
                        <span>
                          Showing {shown.length} indicators for {GEO_TYPE_LABEL[areaType]} <code>{detail.geo_id}</code>
                          {hiddenCount > 0 && ` (${hiddenCount} suppressed with CV > 30%)`}.
                        </span>
                      </div>

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        {shown.map((o) => (
                          <MetricCard
                            key={`${o.metric_code}-${o.geo_vintage}`}
                            obs={o}
                            name={`${metrics.name(o.metric_code)} (${o.geo_vintage})`}
                            caveat={metrics.byCode[o.metric_code]?.caveat}
                          />
                        ))}
                      </div>

                      {/* Un-spliced Historical Trend Chart */}
                      <section className="panel p-4 space-y-3" aria-label="Historical indicator trend">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h2 className="panel-title">Historical Trend ({metrics.name(selectedMetric)})</h2>
                          <label className="flex items-center gap-1.5 text-xs">
                            <span className="text-ink-2">Series metric:</span>
                            <select
                              className="control-input py-1 max-w-[min(20rem,100%)]"
                              value={selectedMetric}
                              onChange={(e) => setSelectedMetric(e.target.value)}
                            >
                              {metricChoices.map((m) => (
                                <option key={m} value={m}>
                                  {metrics.name(m)}
                                </option>
                              ))}
                            </select>
                          </label>
                        </div>
                        {seriesSegments.length > 0 ? (
                          <LineChart
                            segments={seriesSegments}
                            unit={seriesSegments[0]?.unit ?? "USD"}
                            title={`${metrics.name(selectedMetric)} — ${detail.geo_id}`}
                          />
                        ) : (
                          <p className="text-xs text-ink-2">No historical time series recorded for {selectedMetric} in this area.</p>
                        )}
                      </section>

                      <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                    </div>
                  );
                }}
              </Async>
            ) : (
              <section className="panel p-4 text-xs text-ink-2 space-y-2">
                <p className="font-semibold text-ink">Select any 5-digit ZCTA or USPS ZIP above</p>
                <p>
                  Enter a 5-digit ZCTA (e.g., Anchorage AK <code>99501</code>, Honolulu HI <code>96815</code>, Austin TX <code>78701</code>) or pick
                  from the matched list on the left to load ACS 5-year estimates, cross-county overlaps, nearby areas, and historical trends.
                </p>
              </section>
            )}
          </section>
        </div>
      )}

      {/* Live Single-Release Rankings (/api/v1/small-areas/rankings) */}
      {!typeNotBuilt && (
        <section className="panel overflow-hidden" aria-label="Small-area rankings">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">
                {GEO_TYPE_LABEL[areaType]} Rankings — {metrics.name(rankingMetric)}
              </h2>
              <p className="text-[11px] text-ink-2">
                Single-release, single-period descriptive rankings. Neighboring ranks are frequently within the 90% margin of error.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <select
                aria-label="Ranking metric"
                className="control-input py-1 max-w-[min(18rem,100%)]"
                value={rankingMetric}
                onChange={(e) => setRankingMetric(e.target.value)}
              >
                {metricChoices.map((m) => (
                  <option key={m} value={m}>
                    {metrics.name(m)}
                  </option>
                ))}
              </select>
              <select
                aria-label="Ranking order"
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
                  maxHeight={340}
                  columns={[
                    { key: "rank", header: "Rank", className: "num", render: (r) => <span className="font-mono text-xs">{r.rank}</span> },
                    {
                      key: "geo",
                      header: GEO_TYPE_LABEL[areaType],
                      render: (r) => (
                        <button type="button" className="text-left text-xs text-accent underline" onClick={() => selectArea(r.geo_id)}>
                          {r.name ?? r.geo_id} <span className="font-mono text-[10px] text-ink-2">({r.geo_id})</span>
                        </button>
                      ),
                    },
                    {
                      key: "val",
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
