"use client";

import { Async, useMetrics } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { CompareResult, MAX, parseGeoList } from "@/components/CompareResult";
import { GEO_TYPE_LABEL } from "@/lib/format";
import { geoKey, parseGeo, useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Comparison, Envelope, GeographyDetail } from "@/types/api";


function GeoName({ g, snapshot }: { g: string; snapshot: string | null }) {
  const p = parseGeo(g)!;
  const d = useApi<Envelope<GeographyDetail>>(apiUrl(`/geographies/${p.type}/${p.id}`, { snapshot_id: snapshot }));
  return <>{d.data?.data.vintages[0]?.name ?? g}</>;
}

export default function ComparePage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const geos = parseGeoList(sel.get("geos") ?? (sel.geo ? geoKey(sel.geo) : null));
  const metric = sel.get("metric") ?? "acs_homeownership_rate";
  const product = sel.get("product");
  const setGeos = (list: string[]) => sel.update({ geos: list.join(",") || null });
  const ready = geos.length >= 2;
  const cmp = useApi<Envelope<Comparison>>(
    ready ? apiUrl("/compare", { geo: geos, metric, product, ...sel.apiParams }) : null,
  );
  const options = metrics.list.filter((m) => m.observations > 0 && !m.metric_code.endsWith("_distribution") && !m.metric_code.startsWith("fhfa_"));

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Compare markets</h1>
      <div className="flex flex-wrap items-end gap-3">
        {geos.length < MAX && (
          <GeoSearch
            snapshot={sel.snapshot}
            label={`Add a market (${geos.length}/${MAX})`}
            onSelect={(h) => setGeos([...geos, `${h.geo_type}:${h.geo_id}`].filter((g, i, a) => a.indexOf(g) === i))}
          />
        )}
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Measure
          <select className="max-w-[min(24rem,calc(100vw-2rem))] rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink" value={metric} onChange={(e) => sel.update({ metric: e.target.value })}>
            {options.map((m) => (
              <option key={m.metric_code} value={m.metric_code}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Product
          <select className="rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink" value={product ?? ""} onChange={(e) => sel.update({ product: e.target.value || null })}>
            <option value="">Latest common release</option>
            <option value="acs1">ACS 1-year</option>
            <option value="acs5">ACS 5-year</option>
          </select>
        </label>
      </div>
      <ul className="flex flex-wrap gap-2" aria-label="Selected markets">
        {geos.map((g) => (
          <li key={g} className="flex items-center gap-2 rounded-full border border-axis bg-surface px-3 py-1 text-sm">
            <GeoName g={g} snapshot={sel.snapshot} />
            <span className="text-xs text-ink-2">{GEO_TYPE_LABEL[parseGeo(g)!.type]}</span>
            <button type="button" aria-label={`Remove ${g}`} className="text-ink-2 hover:text-critical" onClick={() => setGeos(geos.filter((x) => x !== g))}>
              ✕
            </button>
          </li>
        ))}
      </ul>
      {!ready && <p className="text-sm text-ink-2">Add at least two markets (up to five) to compare them on one release.</p>}
      {ready && (
        <Async state={cmp} empty="No single release covers every selected market for this measure. Try ACS 5-year for small geographies, or remove a market.">
          {(env) => (
            <>
              <a
                className="inline-block rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white"
                href={apiUrl("/compare/export.csv", {
                  geo: geos, metric, product: env.data.product, as_of: env.available_as_of, snapshot_id: env.snapshot_id,
                })}
                download
              >
                Export comparison values (CSV)
              </a>
              <CompareResult env={env} metricName={metrics.name(metric)} unit={metrics.byCode[metric]?.unit ?? ""} />
            </>
          )}
        </Async>
      )}
    </div>
  );
}

