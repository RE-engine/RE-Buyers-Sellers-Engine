"use client";

import Link from "next/link";
import { Async, useMetrics } from "@/components/Async";
import { ReliabilityBadge } from "@/components/MetricCard";
import { QualityNotice } from "@/components/QualityNotice";
import { formatMoe, formatValue, GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeoType, Rankings } from "@/types/api";

const TYPES: GeoType[] = ["state", "metro", "county", "school_district_unified", "school_district_elementary", "school_district_secondary"];
const STATE_SCOPED = new Set<GeoType>(["county", "school_district_unified", "school_district_elementary", "school_district_secondary"]);
const PAGE = 50;

export default function RankingsPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const geoType = (TYPES as string[]).includes(sel.get("rank_geo") ?? "") ? (sel.get("rank_geo") as GeoType) : "metro";
  const metric = sel.get("metric") ?? "acs_median_home_value";
  const product = sel.get("product");
  const state = STATE_SCOPED.has(geoType) && /^\d{2}$/.test(sel.get("state") ?? "") ? sel.get("state") : null;
  const order = sel.get("order") === "asc" ? "asc" : "desc";
  const unreliable = sel.get("unreliable") === "1";
  const page = Math.max(0, Number(sel.get("page") ?? 0) || 0);
  const r = useApi<Envelope<Rankings>>(
    apiUrl("/rankings", { metric, geo_type: geoType, product, state, order, include_unreliable: unreliable, limit: PAGE, offset: page * PAGE, ...sel.apiParams }),
  );
  const options = metrics.list.filter((m) => m.observations > 0 && !m.metric_code.endsWith("_distribution") && !m.metric_code.startsWith("fhfa_"));
  const control = "rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink";

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Rankings</h1>
      <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => e.preventDefault()}>
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Measure
          <select className={`${control} max-w-[min(24rem,calc(100vw-2rem))]`} value={metric} onChange={(e) => sel.update({ metric: e.target.value, page: null })}>
            {options.map((m) => (
              <option key={m.metric_code} value={m.metric_code}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Geography
          <select className={control} value={geoType} onChange={(e) => sel.update({ rank_geo: e.target.value, page: null })}>
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {GEO_TYPE_LABEL[t]}
              </option>
            ))}
          </select>
        </label>
        {STATE_SCOPED.has(geoType) && (
          <label className="flex flex-col gap-1 text-xs text-ink-2">
            State FIPS
            <input className={`${control} w-20`} inputMode="numeric" pattern="\d{2}" maxLength={2} placeholder="e.g. 48" defaultValue={state ?? ""}
              onBlur={(e) => sel.update({ state: /^\d{2}$/.test(e.target.value) ? e.target.value : null, page: null })} />
          </label>
        )}
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Product
          <select className={control} value={product ?? ""} onChange={(e) => sel.update({ product: e.target.value || null, page: null })}>
            <option value="">Latest release</option>
            <option value="acs1">ACS 1-year</option>
            <option value="acs5">ACS 5-year</option>
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-ink-2">
          Order
          <select className={control} value={order} onChange={(e) => sel.update({ order: e.target.value, page: null })}>
            <option value="desc">Highest first</option>
            <option value="asc">Lowest first</option>
          </select>
        </label>
        <label className="flex items-center gap-1 text-sm">
          <input type="checkbox" checked={unreliable} onChange={(e) => sel.update({ unreliable: e.target.checked ? "1" : null, page: null })} />
          Include unreliable estimates (CV &gt; 30%)
        </label>
      </form>
      <Async state={r} empty="No values for this measure and geography.">
        {(env) => {
          const d = env.data;
          const total = env.page?.total ?? 0;
          return (
            <div className="space-y-2">
              <p className="text-sm">
                Release <code>{d.release_id}</code> · period ending {d.period_end} · {total.toLocaleString()} ranked
                {d.excluded_unreliable > 0 && ` · ${d.excluded_unreliable.toLocaleString()} unreliable estimates excluded`}
              </p>
              <table className="data bg-surface">
                <thead>
                  <tr>
                    <th scope="col" className="num">Rank</th>
                    <th scope="col">Geography</th>
                    <th scope="col" className="num">Value</th>
                    <th scope="col" className="num">MOE (90%)</th>
                    <th scope="col" className="num">Percentile</th>
                    <th scope="col">Reliability</th>
                  </tr>
                </thead>
                <tbody>
                  {d.rows.map((row) => (
                    <tr key={row.geo_id}>
                      <td className="num">{row.rank}</td>
                      <td>
                        <Link className="text-accent underline" href={sel.href("/explore/", { geo: `${geoType}:${row.geo_id}` })}>
                          {row.name ?? row.geo_id}
                        </Link>
                      </td>
                      <td className="num">{formatValue(row.value, row.unit)}</td>
                      <td className="num">{formatMoe(row.moe, row.unit) ?? "—"}</td>
                      <td className="num">{row.percentile}</td>
                      <td>
                        <ReliabilityBadge grade={row.reliability} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <nav aria-label="Pages" className="flex items-center gap-3 text-sm">
                <button type="button" className="underline disabled:text-ink-2 disabled:no-underline" disabled={page === 0} onClick={() => sel.update({ page: String(page - 1) })}>
                  Previous
                </button>
                <span>
                  Page {page + 1} of {Math.max(1, Math.ceil(total / PAGE))}
                </span>
                <button type="button" className="underline disabled:text-ink-2 disabled:no-underline" disabled={(page + 1) * PAGE >= total} onClick={() => sel.update({ page: String(page + 1) })}>
                  Next
                </button>
              </nav>
              <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
            </div>
          );
        }}
      </Async>
    </div>
  );
}
