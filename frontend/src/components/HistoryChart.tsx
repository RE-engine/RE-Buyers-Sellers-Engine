"use client";

import { useState } from "react";
import { LineChart } from "./LineChart";
import { buildCsv, downloadCsv } from "@/lib/export";
import { productName } from "@/lib/format";
import { clipSegments, inferFrequency, RANGES, rebaseSegments, spanYears, type RangeKey } from "@/lib/kpi";
import type { Envelope, Series } from "@/types/api";

/**
 * Historical series with time-range selection, optional index normalization (first value = 100) and a CSV of exactly
 * the range shown. Segments stay separate (no splicing across products or boundary vintages) and nothing is interpolated.
 */
export function HistoryChart({ env, title, defaultRange = "Max" }: { env: Envelope<Series>; title: string; defaultRange?: RangeKey }) {
  const [range, setRange] = useState<RangeKey>(defaultRange);
  const [rebased, setRebased] = useState(false);
  const all = env.data.segments;
  const span = spanYears(all);
  const years = RANGES.find(([k]) => k === range)?.[1] ?? null;
  const clipped = clipSegments(all, years);
  const indexed = rebased ? rebaseSegments(clipped) : null;
  const shown = indexed ?? clipped;
  const unit = rebased && indexed ? "index" : (all[0]?.unit ?? "");
  const freq = inferFrequency(clipped.flatMap((s) => s.points).sort((a, b) => a.period_end.localeCompare(b.period_end)));
  const nulls = clipped.reduce((n, s) => n + s.points.filter((p) => p.value === null).length, 0);

  const exportCsv = () => {
    const rows = clipped.flatMap((s, si) =>
      s.points.map((p, pi) => [
        env.data.geo_type,
        env.data.geo_id,
        env.data.metric,
        env.data.category,
        s.product,
        s.geo_vintage,
        p.period_label,
        p.period_end,
        p.value,
        indexed ? indexed[si].points[pi].value : null,
        p.moe,
        s.unit,
        p.missing_reason,
        p.release_id,
        p.available_from,
      ]),
    );
    downloadCsv(
      `${env.data.metric}_${env.data.geo_type}_${env.data.geo_id}_${range}.csv`,
      buildCsv(
        ["geo_type", "geo_id", "metric_code", "category", "product", "geo_vintage", "period_label", "period_end", "value", "index_first_100", "moe_90", "unit", "missing_reason", "release_id", "available_from"],
        rows,
        { snapshotId: env.snapshot_id, asOf: env.available_as_of ?? null, attribution: env.attribution },
      ),
    );
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs">
        <div className="range-group" role="group" aria-label="Time range">
          {RANGES.map(([k, y]) => (
            <button
              key={k}
              type="button"
              aria-pressed={range === k}
              disabled={y !== null && y > Math.ceil(span) + 1 && k !== "1Y"}
              onClick={() => setRange(k)}
            >
              {k}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-1.5">
          <input type="checkbox" checked={rebased} onChange={(e) => setRebased(e.target.checked)} />
          Index to 100 at start
        </label>
        <button type="button" className="ctx-action" onClick={exportCsv}>
          Download CSV
        </button>
        <span className="text-ink-2">
          {freq === "unknown" ? "Single observation" : `${freq[0].toUpperCase()}${freq.slice(1)} observations`}
          {" · "}
          {clipped.map((s) => productName(s.product)).filter((v, i, a) => a.indexOf(v) === i).join(", ")}
          {nulls > 0 && ` · ${nulls} missing ${nulls === 1 ? "period" : "periods"} shown as gaps`}
        </span>
      </div>
      {rebased && !indexed && <p className="text-xs text-ink-2">Index normalization needs a positive first value in every segment; showing levels.</p>}
      <div className="overflow-x-auto">
        <LineChart segments={shown} unit={unit} title={rebased && indexed ? `${title}, first value = 100` : title} />
      </div>
      {env.attribution?.length ? <p className="text-[11px] text-ink-2">Source: {env.attribution.join(" ")}</p> : null}
    </div>
  );
}
