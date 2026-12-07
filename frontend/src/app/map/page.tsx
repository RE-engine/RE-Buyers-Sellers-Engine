"use client";

import Link from "next/link";
import { useMemo } from "react";
import { Async, useMetrics } from "@/components/Async";
import { QualityNotice } from "@/components/QualityNotice";
import { ReliabilityBadge } from "@/components/MetricCard";
import { formatMoe, formatValue, missingReasonText, productName, GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { CLASS_COLORS, MarketMap, NA_COLOR, type Boundaries } from "@/maps/MarketMap";
import { apiUrl, useApi } from "@/services/api";
import type { Coverage, Envelope, MapData, MapGeoType } from "@/types/api";

const GEO_TYPES: MapGeoType[] = ["state", "metro", "county"];
// Metrics with one value per geography (no category breakdown) can be mapped; FHFA is mapped on its quarterly series.
const CATEGORY: Record<string, string> = { fhfa_hpi_po_sa: "quarterly", fhfa_hpi_at_nsa: "quarterly" };
const DISTRIBUTIONS = /_distribution$/;

export default function MapPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const geoType = (GEO_TYPES as string[]).includes(sel.get("map_geo") ?? "") ? (sel.get("map_geo") as MapGeoType) : "county";
  const metric = sel.get("metric") ?? "acs_median_home_value";
  const category = CATEGORY[metric] ?? "";
  const options = metrics.list.filter((m) => m.observations > 0 && !DISTRIBUTIONS.test(m.metric_code) && m.status !== "blocked_pending_owner_decision");

  const cov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric, geo_type: geoType, snapshot_id: sel.snapshot }));
  const products = [...new Set((cov.data?.data.releases ?? []).map((r) => r.product))];
  // Default product: the one whose best release covers the most geographies (ACS 5-year for counties).
  const best = (cov.data?.data.releases ?? []).reduce<{ product: string; available: number } | null>(
    (a, r) => (!a || r.available > a.available ? { product: r.product, available: r.available } : a),
    null,
  );
  const product = products.includes(sel.get("product") ?? "") ? sel.get("product")! : best?.product ?? null;

  const values = useApi<Envelope<MapData>>(
    product ? apiUrl(`/map/${geoType}`, { metric, product, category, ...sel.apiParams }) : null,
  );
  const bounds = useApi<Boundaries>(apiUrl(`/boundaries/${geoType}`, { snapshot_id: sel.snapshot }));
  const names = useMemo(() => new Map((bounds.data?.features ?? []).map((f) => [f.properties.geo_id, f.properties.name])), [bounds.data]);
  const selectedId = sel.geo?.type === geoType ? sel.geo.id : null;

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Map</h1>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Geography
          <select className="rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink" value={geoType} onChange={(e) => sel.update({ map_geo: e.target.value, product: null })}>
            {GEO_TYPES.map((g) => (
              <option key={g} value={g}>
                {GEO_TYPE_LABEL[g]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Measure
          <select className="max-w-[min(24rem,calc(100vw-2rem))] rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink" value={metric} onChange={(e) => sel.update({ metric: e.target.value, product: null })}>
            {options.map((m) => (
              <option key={m.metric_code} value={m.metric_code}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Product
          <select className="rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink" value={product ?? ""} onChange={(e) => sel.update({ product: e.target.value })} disabled={!products.length}>
            {products.map((p) => (
              <option key={p} value={p}>
                {productName(p)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {cov.data && !products.length && <p className="text-sm text-ink-2">No {metrics.name(metric)} values for {GEO_TYPE_LABEL[geoType].toLowerCase()} geographies in this snapshot.</p>}
      <Async state={values} empty="No values for this measure, geography and date.">
        {(env) => {
          const d = env.data;
          const ranges = CLASS_COLORS.map((c, i) => ({
            color: c,
            from: i === 0 ? null : d.breaks[i - 1],
            to: i < d.breaks.length ? d.breaks[i] : null,
          }));
          const missing = (names.size || 0) - d.values.filter((v) => v.value !== null).length;
          return (
            <div className="space-y-3">
              <p className="text-sm">
                <strong>{metrics.name(d.metric)}</strong> · {productName(d.product)} · {d.period_label} · release <code>{d.release_id}</code> ·{" "}
                {d.published.toLocaleString()} {GEO_TYPE_LABEL[geoType].toLowerCase()} values
              </p>
              <div className="grid gap-3 lg:grid-cols-[1fr_16rem]">
                <Async state={bounds} empty="No boundaries in this snapshot.">
                  {(b) => (
                    <MarketMap
                      boundaries={b}
                      data={d}
                      selectedId={selectedId}
                      label={`${metrics.name(d.metric)} by ${GEO_TYPE_LABEL[geoType].toLowerCase()}`}
                      onSelect={(id) => sel.update({ geo: `${geoType}:${id}` })}
                    />
                  )}
                </Async>
                <aside className="space-y-3">
                  <section aria-label="Legend" className="rounded-lg border border-line bg-surface p-3 text-xs">
                    <h2 className="mb-2 font-semibold">Quintiles of published values</h2>
                    <ul className="space-y-1">
                      {(d.breaks.length ? ranges : [ranges[2]]).map((r) => (
                        <li key={r.color} className="flex items-center gap-2">
                          <span className="swatch inline-block h-3 w-5 rounded-sm" style={{ background: r.color }} aria-hidden="true" />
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
                        <span className="swatch inline-block h-3 w-5 rounded-sm border border-axis" style={{ background: NA_COLOR }} aria-hidden="true" />
                        Unavailable ({Math.max(0, missing).toLocaleString()}): not published or not in release
                      </li>
                    </ul>
                  </section>
                  {sel.geo && sel.geo.type !== geoType && (
                    <p className="rounded-lg border border-line bg-surface p-3 text-xs text-ink-2">
                      The selected market is a {GEO_TYPE_LABEL[sel.geo.type].toLowerCase()}; switch Geography to highlight it, or pick an area on the map.
                    </p>
                  )}
                  {sel.geo && sel.geo.type === geoType && (
                    <section className="rounded-lg border border-line bg-surface p-3 text-sm">
                      <h2 className="text-xs font-semibold text-ink-2">Selected</h2>
                      <p className="font-medium">{names.get(sel.geo.id) ?? sel.geo.id}</p>
                      {selectedId && (() => {
                        const v = d.values.find((x) => x.geo_id === selectedId);
                        return <p>{v ? `${formatValue(v.value, v.unit)} ${formatMoe(v.moe, v.unit) ?? ""}` : "Unavailable: not in this release"}</p>;
                      })()}
                      <Link href={sel.href("/explore/")} className="text-accent underline">
                        Open market profile
                      </Link>
                    </section>
                  )}
                </aside>
              </div>
              <details className="rounded-lg border border-line bg-surface p-3">
                <summary className="cursor-pointer text-sm font-medium">Table view ({d.values.length.toLocaleString()} rows)</summary>
                <div className="mt-2 max-h-96 overflow-auto">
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
                      {[...d.values]
                        .sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity))
                        .map((v) => (
                          <tr key={v.geo_id}>
                            <td>
                              <button type="button" className="text-left text-accent underline" onClick={() => sel.update({ geo: `${geoType}:${v.geo_id}` })}>
                                {names.get(v.geo_id) ?? v.geo_id}
                              </button>
                            </td>
                            <td>{v.geo_id}</td>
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
              </details>
              <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
            </div>
          );
        }}
      </Async>
    </div>
  );
}
