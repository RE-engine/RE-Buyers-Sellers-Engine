"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { defaultCategoryForMetric, formatMoe, formatObservationValue, FREQUENCY_OPTIONS_BY_METRIC, GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import type { Boundaries } from "@/maps/MarketMap";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeoType, Rankings } from "@/types/api";

const TYPES: GeoType[] = ["nation", "region", "census_division", "state", "metro", "metro_division", "county", "school_district_unified", "school_district_elementary", "school_district_secondary"];
const STATE_SCOPED = new Set<GeoType>(["county", "school_district_unified", "school_district_elementary", "school_district_secondary"]);
const PAGE = 50;

export default function RankingsPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const [filterText, setFilterText] = useState("");
  const [localSort, setLocalSort] = useState<"rank" | "name">("rank");

  const geoType = (TYPES as string[]).includes(sel.get("rank_geo") ?? "") ? (sel.get("rank_geo") as GeoType) : "metro";
  const metric = sel.get("metric") ?? "acs_median_home_value";
  const freqOptions = FREQUENCY_OPTIONS_BY_METRIC[metric] ?? null;
  const category = defaultCategoryForMetric(metric, sel.get("category"));
  const product = sel.get("product");
  const state = STATE_SCOPED.has(geoType) && /^\d{2}$/.test(sel.get("state") ?? "") ? sel.get("state") : null;
  const order = sel.get("order") === "asc" ? "asc" : "desc";
  const unreliable = sel.get("unreliable") === "1";
  const page = Math.max(0, Number(sel.get("page") ?? 0) || 0);

  const stateBounds = useApi<Boundaries>(STATE_SCOPED.has(geoType) ? apiUrl("/boundaries/state", { snapshot_id: sel.snapshot }) : null);
  const stateOptions = useMemo(
    () =>
      [...(stateBounds.data?.features ?? [])]
        .map((f) => ({ id: f.properties.geo_id, name: f.properties.name }))
        .sort((a, b) => a.name.localeCompare(b.name)),
    [stateBounds.data],
  );

  const r = useApi<Envelope<Rankings>>(
    apiUrl("/rankings", { metric, category, geo_type: geoType, product, state, order, include_unreliable: unreliable, limit: PAGE, offset: page * PAGE, ...sel.apiParams }),
  );
  const options = metrics.list.filter((m) => m.observations > 0 && !m.metric_code.endsWith("_distribution"));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Market Rankings &amp; Screening</h1>
          <p className="text-xs text-ink-2">Single-release cross-sectional rankings with CV reliability filtering and percentile placement.</p>
        </div>
        <Link href={sel.href("/indices/")} className="text-xs text-accent underline">
          Experimental multi-factor indices →
        </Link>
      </div>

      <form className="panel flex flex-wrap items-end gap-3 p-3 min-w-0" onSubmit={(e) => e.preventDefault()}>
        <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
          Measure
          <select className="control-input max-w-[min(24rem,100%)]" value={metric} onChange={(e) => sel.update({ metric: e.target.value, category: null, page: null })}>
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
            <select className="control-input" value={category} onChange={(e) => sel.update({ category: e.target.value, page: null })}>
              {freqOptions.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
          Geography
          <select className="control-input" value={geoType} onChange={(e) => sel.update({ rank_geo: e.target.value, page: null })}>
            {TYPES.map((t) => (
              <option key={t} value={t}>
                {GEO_TYPE_LABEL[t]}
              </option>
            ))}
          </select>
        </label>
        {STATE_SCOPED.has(geoType) && (
          <>
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              State
              <select className="control-input" value={state ?? ""} onChange={(e) => sel.update({ state: e.target.value || null, page: null })}>
                <option value="">All states</option>
                {stateOptions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.id})
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              State FIPS
              <input
                className="control-input w-20 font-mono"
                inputMode="numeric"
                pattern="\d{2}"
                maxLength={2}
                placeholder="e.g. 48"
                defaultValue={state ?? ""}
                onBlur={(e) => sel.update({ state: /^\d{2}$/.test(e.target.value) ? e.target.value : null, page: null })}
              />
            </label>
          </>
        )}
        <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
          Product
          <select className="control-input" value={product ?? ""} onChange={(e) => sel.update({ product: e.target.value || null, page: null })}>
            <option value="">Latest release</option>
            <option value="acs1">ACS 1-year</option>
            <option value="acs5">ACS 5-year</option>
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
          Order
          <select className="control-input" value={order} onChange={(e) => sel.update({ order: e.target.value, page: null })}>
            <option value="desc">Highest first</option>
            <option value="asc">Lowest first</option>
          </select>
        </label>
        <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
          Filter page
          <input
            type="search"
            className="control-input w-44"
            placeholder="Name or GEOID…"
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
          Sort view
          <select className="control-input" value={localSort} onChange={(e) => setLocalSort(e.target.value as typeof localSort)}>
            <option value="rank">Rank order</option>
            <option value="name">Name (A–Z)</option>
          </select>
        </label>
        <label className="flex items-center gap-1.5 pb-1 text-xs">
          <input type="checkbox" checked={unreliable} onChange={(e) => sel.update({ unreliable: e.target.checked ? "1" : null, page: null })} />
          Include unreliable (CV &gt; 30%)
        </label>
        {r.data && (
          <button
            type="button"
            className="btn-terminal"
            onClick={() => {
              const env = r.data!;
              const csv = buildCsv(
                ["rank", "geo_type", "geo_id", "name", "period", "value", "moe", "unit", "percentile", "reliability"],
                env.data.rows.map((row) => [row.rank, geoType, row.geo_id, row.name, row.period_label, row.value, row.moe, row.unit, row.percentile, row.reliability]),
                { snapshotId: env.snapshot_id, asOf: env.available_as_of, releaseId: env.data.release_id, attribution: env.attribution },
              );
              downloadCsv(`rankings-${geoType}-${metric}-p${page + 1}.csv`, csv);
            }}
          >
            Export Page CSV
          </button>
        )}
      </form>

      <Async state={r} empty="No values for this measure and geography.">
        {(env) => {
          const d = env.data;
          const total = env.page?.total ?? 0;
          const q = filterText.trim().toLowerCase();
          const filtered = q ? d.rows.filter((row) => (row.name ?? "").toLowerCase().includes(q) || row.geo_id.toLowerCase().includes(q)) : d.rows;
          const rows = localSort === "name" ? [...filtered].sort((a, b) => (a.name ?? a.geo_id).localeCompare(b.name ?? b.geo_id)) : filtered;
          return (
            <div className="space-y-3">
              {unreliable && (
                <Notice kind="warning" title="Unreliable estimates (CV > 30%) included">
                  High-variance estimates with Coefficient of Variation above 30% are included in this table; extreme ranks may reflect small-sample noise rather than true market ordering.
                </Notice>
              )}
              <p className="text-xs text-ink-2">
                Release <code>{d.release_id}</code> · period ending {d.period_end} · {total.toLocaleString()} ranked
                {d.excluded_unreliable > 0 && ` · ${d.excluded_unreliable.toLocaleString()} unreliable estimates excluded`}
              </p>
              <div className="panel overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="data">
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
                      {rows.map((row) => (
                        <tr key={row.geo_id}>
                          <td className="num font-mono">{row.rank}</td>
                          <td>
                            <Link className="font-medium text-accent underline" href={sel.href("/explore/", { geo: `${geoType}:${row.geo_id}` })}>
                              {row.name ?? row.geo_id}
                            </Link>
                            <span className="ml-1.5 font-mono text-[11px] text-ink-2">{row.geo_id}</span>
                          </td>
                          <td className="num font-semibold">{formatObservationValue(row.value, row.unit, row.quality_flags, metric)}</td>
                          <td className="num">{formatMoe(row.moe, row.unit) ?? "—"}</td>
                          <td className="num">{row.percentile}</td>
                          <td>
                            <ReliabilityBadge grade={row.reliability} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              <nav aria-label="Pages" className="flex items-center gap-3 text-xs">
                <button type="button" className="btn-terminal" disabled={page === 0} onClick={() => sel.update({ page: String(page - 1) })}>
                  Previous
                </button>
                <span className="tabular text-ink-2">
                  Page {page + 1} of {Math.max(1, Math.ceil(total / PAGE))}
                </span>
                <button type="button" className="btn-terminal" disabled={(page + 1) * PAGE >= total} onClick={() => sel.update({ page: String(page + 1) })}>
                  Next
                </button>
              </nav>
              <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} excludedUndated={env.excluded_undated_releases} />
            </div>
          );
        }}
      </Async>
    </div>
  );
}
