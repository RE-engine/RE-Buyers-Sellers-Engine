"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { ReliabilityBadge } from "@/components/MetricCard";
import { QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { defaultCategoryForMetric, formatGrowth, formatMoe, formatValue, FREQUENCY_OPTIONS_BY_METRIC, GEO_TYPE_LABEL, missingReasonText, productName } from "@/lib/format";
import { geoKey, useSelection } from "@/lib/selection";
import { useWorkspace } from "@/lib/workspace";
import { CLASS_COLORS, MarketMap, NA_COLOR, type Boundaries } from "@/maps/MarketMap";
import { apiUrl, useApi } from "@/services/api";
import type { Coverage, Envelope, GeographyDetail, MapData, MapGeoType, Observation, Profile, Signals } from "@/types/api";

const GEO_TYPES: MapGeoType[] = ["state", "metro", "county"];
const DISTRIBUTIONS = /_distribution$/;

const QUICK_OVERLAYS: [string, string][] = [
  ["acs_median_home_value", "Home value"],
  ["acs_median_household_income", "Income"],
  ["acs_price_to_income", "Price/Income"],
  ["acs_vacancy_rate", "Vacancy"],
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
  const [showAllRows, setShowAllRows] = useState(false);

  const geoType = (GEO_TYPES as string[]).includes(sel.get("map_geo") ?? "") ? (sel.get("map_geo") as MapGeoType) : "county";
  const stateFilter = geoType === "county" && /^\d{2}$/.test(sel.get("state") ?? "") ? sel.get("state") : null;
  const metric = sel.get("metric") ?? "acs_median_home_value";
  const freqOptions = FREQUENCY_OPTIONS_BY_METRIC[metric] ?? null;
  const category = defaultCategoryForMetric(metric, sel.get("category"));
  const options = metrics.list.filter((m) => m.observations > 0 && !DISTRIBUTIONS.test(m.metric_code) && m.status !== "blocked_pending_owner_decision");
  const availableCodes = useMemo(() => new Set(options.map((m) => m.metric_code)), [options]);

  const cov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric, geo_type: geoType, snapshot_id: sel.snapshot }));
  const products = [...new Set((cov.data?.data.releases ?? []).map((r) => r.product))];
  const best = (cov.data?.data.releases ?? []).reduce<{ product: string; available: number } | null>(
    (a, r) => (!a || r.available > a.available ? { product: r.product, available: r.available } : a),
    null,
  );
  const product = products.includes(sel.get("product") ?? "") ? sel.get("product")! : best?.product ?? null;

  const values = useApi<Envelope<MapData>>(
    product ? apiUrl(`/map/${geoType}`, { metric, product, category, ...sel.apiParams }) : null,
  );
  const bounds = useApi<Boundaries>(apiUrl(`/boundaries/${geoType}`, { snapshot_id: sel.snapshot }));
  const stateBounds = useApi<Boundaries>(apiUrl("/boundaries/state", { snapshot_id: sel.snapshot }));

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
          <h1 className="text-xl font-semibold tracking-tight">Geographic Intelligence &amp; Spatial Heatmaps</h1>
          <p className="text-xs text-ink-2">
            Choropleth across U.S. states, metropolitan CBSAs, and counties. ZIP-code (ZCTA) geometries are unavailable in this snapshot.
          </p>
        </div>
        <span className="rounded border border-line bg-surface px-2 py-0.5 font-mono text-[11px] text-ink-2">
          ZIP/ZCTA: Unavailable
        </span>
      </div>

      {/* Filter & Spatial Drill-Down Controls */}
      <div className="panel p-3 space-y-2.5">
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Geography Level
            <select
              className="control-input"
              value={geoType}
              onChange={(e) => sel.update({ map_geo: e.target.value, product: null, state: null })}
            >
              {GEO_TYPES.map((g) => (
                <option key={g} value={g}>
                  {GEO_TYPE_LABEL[g]}
                </option>
              ))}
            </select>
          </label>

          {geoType === "county" && (
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              Focus State (Drill-down)
              <select
                className="control-input"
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

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Measure
            <select
              className="control-input max-w-[min(24rem,calc(100vw-2rem))]"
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
                metric === code ? "border-accent bg-accent-soft text-ink" : "border-axis bg-surface-2 text-ink-2 hover:text-ink"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {cov.data && !products.length && (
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
                      label={`${metrics.name(d.metric)} by ${GEO_TYPE_LABEL[geoType].toLowerCase()}`}
                      onSelect={(id) => sel.update({ geo: `${geoType}:${id}` })}
                    />
                  )}
                </Async>

                <aside className="space-y-3">
                  <section aria-label="Legend" className="panel p-3 text-xs">
                    <h2 className="mb-2 text-[11px] font-bold uppercase tracking-wider text-ink-2">Quintiles of published values</h2>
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
                      {sortedRows.length > 250 && (
                        <button type="button" className="text-accent underline" onClick={() => setShowAllRows((v) => !v)}>
                          {showAllRows ? "Cap at 250 rows" : `Render all ${sortedRows.length.toLocaleString()} rows`}
                        </button>
                      )}
                    </div>
                    <div tabIndex={0} aria-label="Map values table" className="mt-2 max-h-96 overflow-auto">
                      <table className="data">
                        <thead>
                          <tr>
                            <th scope="col">Geography</th>
                            <th scope="col">GEOID</th>
                            <th scope="col" className="num">Value</th>
                            <th scope="col" className="num">MOE (90%)</th>
                            <th scope="col">Reliability</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(showAllRows ? sortedRows : sortedRows.slice(0, 250)).map((v) => (
                            <tr key={v.geo_id}>
                              <td>
                                <button type="button" className="text-left text-accent underline" onClick={() => sel.update({ geo: `${geoType}:${v.geo_id}` })}>
                                  {names.get(v.geo_id) ?? v.geo_id}
                                </button>
                              </td>
                              <td className="font-mono text-xs">{v.geo_id}</td>
                              <td className="num">{v.value === null ? <span title={missingReasonText(v.missing_reason)}>Unavailable</span> : formatValue(v.value, v.unit)}</td>
                              <td className="num">{formatMoe(v.moe, v.unit) ?? "—"}</td>
                              <td>
                                <ReliabilityBadge grade={v.reliability} />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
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
