"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { formatValue } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { DistributionAnalyticsData, Envelope, GeoType, MapValue, RelationshipAnalyticsData } from "@/types/api";

export interface ScatterPoint {
  geoId: string;
  name: string;
  x: number;
  y: number;
  watched?: boolean;
  active?: boolean;
}

function pearson(pts: { x: number; y: number }[]): number | null {
  if (pts.length < 3) return null;
  const n = pts.length;
  const mx = pts.reduce((a, p) => a + p.x, 0) / n;
  const my = pts.reduce((a, p) => a + p.y, 0) / n;
  let num = 0;
  let dx = 0;
  let dy = 0;
  for (const p of pts) {
    const ux = p.x - mx;
    const uy = p.y - my;
    num += ux * uy;
    dx += ux * ux;
    dy += uy * uy;
  }
  const denom = Math.sqrt(dx * dy);
  return denom > 0 ? num / denom : null;
}

function ranksOf(vals: number[]): number[] {
  const indexed = vals.map((v, i) => ({ v, i })).sort((a, b) => a.v - b.v);
  const out = new Array<number>(vals.length);
  let i = 0;
  while (i < indexed.length) {
    let j = i;
    while (j + 1 < indexed.length && indexed[j + 1].v === indexed[i].v) j++;
    const avgRank = (i + j) / 2 + 1;
    for (let k = i; k <= j; k++) out[indexed[k].i] = avgRank;
    i = j + 1;
  }
  return out;
}

export function spearman(pts: { x: number; y: number }[]): number | null {
  if (pts.length < 3) return null;
  const rx = ranksOf(pts.map((p) => p.x));
  const ry = ranksOf(pts.map((p) => p.y));
  return pearson(rx.map((x, idx) => ({ x, y: ry[idx] })));
}

export function CrossMarketScatter({
  points,
  xLabel,
  yLabel,
  xUnit,
  yUnit,
  geoType,
}: {
  points: ScatterPoint[];
  xLabel: string;
  yLabel: string;
  xUnit?: string | null;
  yUnit?: string | null;
  geoType: GeoType;
}) {
  const sel = useSelection();
  const [hovered, setHovered] = useState<ScatterPoint | null>(null);
  const [showTable, setShowTable] = useState(false);

  const stats = useMemo(() => {
    if (points.length < 3) return null;
    const r = pearson(points);
    const rho = spearman(points);
    const xs = points.map((p) => p.x);
    const ys = points.map((p) => p.y);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);
    const mx = xs.reduce((a, b) => a + b, 0) / xs.length;
    const my = ys.reduce((a, b) => a + b, 0) / ys.length;
    let sxx = 0;
    let sxy = 0;
    for (const p of points) {
      sxx += (p.x - mx) ** 2;
      sxy += (p.x - mx) * (p.y - my);
    }
    const slope = sxx > 0 ? sxy / sxx : 0;
    const intercept = my - slope * mx;
    return { r, rho, minX, maxX, minY, maxY, slope, intercept };
  }, [points]);

  if (!stats || points.length < 3) {
    return (
      <p className="text-xs text-ink-2">
        Need at least 3 geographies with both indicators published to plot cross-market association.
      </p>
    );
  }

  const W = 640;
  const H = 290;
  const PAD = { l: 58, r: 20, t: 18, b: 40 };
  const spanX = stats.maxX - stats.minX || 1;
  const spanY = stats.maxY - stats.minY || 1;
  const sx = (x: number) => PAD.l + ((x - stats.minX) / spanX) * (W - PAD.l - PAD.r);
  const sy = (y: number) => H - PAD.b - ((y - stats.minY) / spanY) * (H - PAD.t - PAD.b);

  const yLine1 = stats.slope * stats.minX + stats.intercept;
  const yLine2 = stats.slope * stats.maxX + stats.intercept;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-3 text-ink-2 tabular">
          <span>
            Sample <strong className="text-ink">n = {points.length.toLocaleString()}</strong>
          </span>
          <span>
            Pearson r = <strong className="text-ink">{stats.r !== null ? stats.r.toFixed(3) : "—"}</strong>
          </span>
          <span>
            Spearman ρ = <strong className="text-ink">{stats.rho !== null ? stats.rho.toFixed(3) : "—"}</strong>
          </span>
          <span className="italic">Association only (not causal or predictive)</span>
        </div>
        <button type="button" className="text-accent underline" onClick={() => setShowTable((v) => !v)}>
          {showTable ? "Hide table" : "Accessible table"}
        </button>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full max-w-3xl border-y border-line bg-surface"
        role="img"
        aria-label={`Scatter plot of ${xLabel} versus ${yLabel}`}
      >
        <line x1={PAD.l} y1={PAD.t} x2={PAD.l} y2={H - PAD.b} stroke="var(--color-axis)" />
        <line x1={PAD.l} y1={H - PAD.b} x2={W - PAD.r} y2={H - PAD.b} stroke="var(--color-axis)" />
        <line
          x1={sx(stats.minX)}
          y1={Math.max(PAD.t, Math.min(H - PAD.b, sy(yLine1)))}
          x2={sx(stats.maxX)}
          y2={Math.max(PAD.t, Math.min(H - PAD.b, sy(yLine2)))}
          stroke="var(--color-ink)"
          strokeDasharray="4 3"
          strokeWidth={1.5}
        />
        {points.slice(0, 1500).map((p) => (
          <circle
            key={p.geoId}
            cx={sx(p.x)}
            cy={sy(p.y)}
            r={p.active || p.watched ? 5 : 3}
            fill={p.active ? "var(--color-ink)" : p.watched ? "var(--color-surface)" : "var(--color-series-2)"}
            fillOpacity={p.active || p.watched ? 1 : 0.5}
            stroke={p.active ? "var(--color-surface)" : p.watched ? "var(--color-ink)" : "none"}
            strokeWidth={p.active || p.watched ? 1.5 : 0}
            className="cursor-pointer"
            onMouseEnter={() => setHovered(p)}
            onMouseLeave={() => setHovered(null)}
          >
            <title>{`${p.name}: X=${formatValue(p.x, xUnit)}, Y=${formatValue(p.y, yUnit)}`}</title>
          </circle>
        ))}
        <text x={PAD.l} y={H - 12} fill="var(--color-ink-2)" fontSize="10">
          {formatValue(stats.minX, xUnit)}
        </text>
        <text x={W - PAD.r} y={H - 12} textAnchor="end" fill="var(--color-ink-2)" fontSize="10">
          {formatValue(stats.maxX, xUnit)}
        </text>
        <text x={(PAD.l + W - PAD.r) / 2} y={H - 12} textAnchor="middle" fill="var(--color-ink)" fontSize="10">
          {xLabel}
        </text>
        <text x={PAD.l - 6} y={PAD.t + 8} textAnchor="end" fill="var(--color-ink-2)" fontSize="10">
          {formatValue(stats.maxY, yUnit)}
        </text>
        <text x={PAD.l - 6} y={H - PAD.b} textAnchor="end" fill="var(--color-ink-2)" fontSize="10">
          {formatValue(stats.minY, yUnit)}
        </text>
      </svg>

      {hovered && (
        <p className="text-xs text-ink-2">
          <strong className="text-ink">{hovered.name}</strong> ({GEO_TYPE_LABEL_SHORT[geoType] ?? geoType} {hovered.geoId}): {xLabel}{" "}
          <strong className="text-ink tabular">{formatValue(hovered.x, xUnit)}</strong> · {yLabel}{" "}
          <strong className="text-ink tabular">{formatValue(hovered.y, yUnit)}</strong>{" "}
          <Link href={sel.href("/explore/", { geo: `${geoType}:${hovered.geoId}` })} className="ml-2 text-accent underline">
            Open profile →
          </Link>
        </p>
      )}

      {showTable && (
        <div className="max-h-56 overflow-auto rounded border border-line">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Geography</th>
                <th scope="col" className="num">{xLabel}</th>
                <th scope="col" className="num">{yLabel}</th>
              </tr>
            </thead>
            <tbody>
              {points.slice(0, 100).map((p) => (
                <tr key={p.geoId}>
                  <td>
                    <Link className="text-accent underline" href={sel.href("/explore/", { geo: `${geoType}:${p.geoId}` })}>
                      {p.name}
                    </Link>
                  </td>
                  <td className="num">{formatValue(p.x, xUnit)}</td>
                  <td className="num">{formatValue(p.y, yUnit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const GEO_TYPE_LABEL_SHORT: Partial<Record<GeoType, string>> = {
  metro: "MSA",
  county: "County",
  state: "State",
};

export function ValueHistogram({
  rows,
  label,
  unit,
  geoType,
  names,
}: {
  rows: MapValue[];
  label: string;
  unit?: string | null;
  geoType: GeoType;
  names: Map<string, string>;
}) {
  const sel = useSelection();
  const analysis = useMemo(() => {
    const valid = rows.filter((r): r is MapValue & { value: number } => r.value !== null && Number.isFinite(r.value));
    if (valid.length < 5) return null;
    const sorted = [...valid].sort((a, b) => a.value - b.value);
    const n = sorted.length;
    const q25 = sorted[Math.floor(n * 0.25)].value;
    const med = sorted[Math.floor(n * 0.5)].value;
    const q75 = sorted[Math.floor(n * 0.75)].value;
    const iqr = q75 - q25;
    const loFence = q25 - 1.5 * iqr;
    const hiFence = q75 + 1.5 * iqr;
    const outliers = sorted.filter((r) => r.value < loFence || r.value > hiFence);

    const min = sorted[0].value;
    const max = sorted[n - 1].value;
    const binsCount = 12;
    const step = (max - min || 1) / binsCount;
    const bins = Array.from({ length: binsCount }, (_, idx) => ({
      lo: min + idx * step,
      hi: min + (idx + 1) * step,
      count: 0,
    }));
    for (const r of sorted) {
      const bi = Math.min(binsCount - 1, Math.max(0, Math.floor((r.value - min) / step)));
      bins[bi].count++;
    }
    const maxCount = Math.max(...bins.map((b) => b.count), 1);
    return { n, q25, med, q75, outliers, bins, maxCount, nullCount: rows.length - valid.length };
  }, [rows]);

  if (!analysis) return <p className="text-xs text-ink-2">Too few observations to summarize distribution.</p>;

  return (
    <div className="space-y-2.5 text-xs">
      <div className="flex flex-wrap gap-4 text-ink-2 tabular">
        <span>Published <strong className="text-ink">{analysis.n.toLocaleString()}</strong></span>
        <span>Null/Unavailable <strong className="text-ink">{analysis.nullCount.toLocaleString()}</strong></span>
        <span>P25 <strong className="text-ink">{formatValue(analysis.q25, unit)}</strong></span>
        <span>Median <strong className="text-ink">{formatValue(analysis.med, unit)}</strong></span>
        <span>P75 <strong className="text-ink">{formatValue(analysis.q75, unit)}</strong></span>
        <span>IQR Outliers <strong className="text-warn">{analysis.outliers.length}</strong></span>
      </div>

      <svg viewBox="0 0 600 130" className="w-full max-w-2xl rounded border border-line bg-surface-2" role="img" aria-label={`${label} distribution histogram`}>
        {analysis.bins.map((b, i) => {
          const bw = 540 / analysis.bins.length;
          const bh = (b.count / analysis.maxCount) * 88;
          return (
            <g key={i}>
              <rect x={30 + i * bw + 1} y={102 - bh} width={Math.max(4, bw - 2)} height={bh} fill="var(--color-series-2)">
                <title>{`${formatValue(b.lo, unit)} – ${formatValue(b.hi, unit)}: ${b.count} geographies`}</title>
              </rect>
            </g>
          );
        })}
        <line x1={30} y1={102} x2={570} y2={102} stroke="var(--color-axis)" />
        <text x={30} y={118} fill="var(--color-ink-2)" fontSize="10">{formatValue(analysis.bins[0].lo, unit)}</text>
        <text x={570} y={118} textAnchor="end" fill="var(--color-ink-2)" fontSize="10">{formatValue(analysis.bins.at(-1)!.hi, unit)}</text>
      </svg>

      {analysis.outliers.length > 0 && (
        <div>
          <p className="font-semibold text-ink-2 mb-1">
            Geographic Outliers (beyond 1.5×IQR · top {Math.min(8, analysis.outliers.length)} shown):
          </p>
          <div className="flex flex-wrap gap-1.5">
            {analysis.outliers
              .slice()
              .sort((a, b) => Math.abs(b.value - analysis.med) - Math.abs(a.value - analysis.med))
              .slice(0, 8)
              .map((o) => (
                <Link
                  key={o.geo_id}
                  href={sel.href("/explore/", { geo: `${geoType}:${o.geo_id}` })}
                  className="rounded border border-warn/40 bg-warn-soft px-2 py-0.5 text-[11px] text-warn hover:underline tabular"
                >
                  {names.get(o.geo_id) ?? o.geo_id}: {formatValue(o.value, unit)}
                </Link>
              ))}
          </div>
        </div>
      )}
    </div>
  );
}

interface EvalRow {
  target: string;
  horizon: number;
  split: string;
  slice: string;
  model: string;
  n: number;
  n_origins: number;
  mae: number;
  rmse: number;
  mase: number | null;
  skill_vs_naive: number | null;
  dm_pvalue_vs_naive: number | null;
  interval_coverage: number | null;
  interval_coverage_se: number | null;
}

export function ForecastEvaluationPanel() {
  const sel = useSelection();
  const res = useApi<Envelope<EvalRow[]>>(
    apiUrl("/forecasts/evaluations", { snapshot_id: sel.snapshot, split: "test", slice: "status_basis", limit: 200 }),
  );
  const [target, setTarget] = useState<string>("");

  if (res.loading || res.error || !res.data?.data.length) return null;

  const targets = [...new Set(res.data.data.map((r) => r.target))];
  const activeTarget = target && targets.includes(target) ? target : targets[0];
  const rows = res.data.data.filter((r) => r.target === activeTarget);
  const maxMae = Math.max(...rows.map((r) => r.mae), 0.001);

  return (
    <section className="panel p-4 space-y-3" aria-label="Out-of-sample model error and coverage comparison">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
        <div>
          <h2 className="panel-title">Out-of-Sample Walk-Forward Model Error &amp; 80% Coverage Comparison</h2>
          <p className="text-[11px] text-ink-2">
            Compares candidate models against the naive baseline on regular test origins (MAE vs nominal 80% interval calibration).
          </p>
        </div>
        <select aria-label="Evaluation target" className="control-input text-xs" value={activeTarget} onChange={(e) => setTarget(e.target.value)}>
          {targets.map((t) => (
            <option key={t} value={t}>
              {t.replaceAll("_", " ")}
            </option>
          ))}
        </select>
      </div>

      <div className="overflow-x-auto">
        <table className="data">
          <thead>
            <tr>
              <th scope="col" className="num">Horizon</th>
              <th scope="col">Model</th>
              <th scope="col" className="num">MAE (pp)</th>
              <th scope="col" className="w-40">Error Bar</th>
              <th scope="col" className="num">Skill vs Naive</th>
              <th scope="col" className="num">80% Coverage (±SE)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.horizon}-${r.model}`}>
                <td className="num">{r.horizon}</td>
                <td className="font-mono text-xs">{r.model}</td>
                <td className="num">{(r.mae * 100).toFixed(2)}%</td>
                <td>
                  <div className="h-2.5 w-full rounded bg-surface-2">
                    <div
                      className={`h-full rounded ${r.model === "naive" ? "bg-axis" : "bg-series-1"}`}
                      style={{ width: `${Math.min(100, (r.mae / maxMae) * 100)}%` }}
                    />
                  </div>
                </td>
                <td className="num">{r.skill_vs_naive !== null ? `${(r.skill_vs_naive * 100).toFixed(1)}%` : "—"}</td>
                <td className="num">
                  {r.interval_coverage !== null ? `${(r.interval_coverage * 100).toFixed(1)}%` : "—"}
                  {r.interval_coverage_se != null && ` ± ${(r.interval_coverage_se * 100).toFixed(1)}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function tokenOf(metric: string, category: string) {
  return category ? `${metric}@${category}` : metric;
}

export function ServerDistributionPanel({
  metric,
  category,
  geoType,
  state,
  reliability,
  unit,
  label,
  fallbackRows,
  names,
}: {
  metric: string;
  category: string;
  geoType: "state" | "county" | "metro";
  state: string | null;
  reliability: "exclude_unreliable" | "include_all";
  unit?: string | null;
  label: string;
  fallbackRows: MapValue[];
  names: Map<string, string>;
}) {
  const sel = useSelection();
  const res = useApi<Envelope<DistributionAnalyticsData>>(
    apiUrl("/analytics/distribution", {
      metric: tokenOf(metric, category),
      geo_type: geoType,
      state,
      reliability,
      bins: 12,
      outliers: 12,
      ...sel.apiParams,
    }),
  );

  if (res.error && (res.error.status === 404 || res.error.code === "http_error")) {
    return fallbackRows.length >= 30 ? (
      <ValueHistogram rows={fallbackRows} label={label} unit={unit} geoType={geoType} names={names} />
    ) : (
      <p className="text-xs text-ink-2">Distribution summary withheld below 30 geographies (minimum sample safeguard).</p>
    );
  }
  if (res.loading) return <p className="text-xs text-ink-2">Computing distribution statistics…</p>;
  if (!res.data) return null;

  const d = res.data.data;
  if (d.withheld || !d.statistics) {
    return (
      <p className="text-xs text-ink-2">
        Distribution withheld ({d.n} published geographies; minimum {d.minimum_n} required: {d.withheld ?? "sample too small"}).
      </p>
    );
  }
  const s = d.statistics;
  const maxC = Math.max(...s.histogram.map((b) => b.count), 1);

  return (
    <div className="space-y-2.5 text-xs">
      <div className="flex flex-wrap gap-3 text-ink-2 tabular">
        <span>n = <strong className="text-ink">{s.n.toLocaleString()}</strong></span>
        <span>CV&gt;30% excluded <strong className="text-ink">{d.excluded_unreliable}</strong></span>
        {typeof d.excluded_censored === "number" && d.excluded_censored > 0 && (
          <span>Capped/censored excluded <strong className="text-ink">{d.excluded_censored}</strong></span>
        )}
        <span>P25 <strong className="text-ink">{formatValue(s.percentiles.p25, unit)}</strong></span>
        <span>Median <strong className="text-ink">{formatValue(s.percentiles.p50, unit)}</strong></span>
        <span>P75 <strong className="text-ink">{formatValue(s.percentiles.p75, unit)}</strong></span>
        <span>Skewness <strong className="text-ink">{s.skewness !== null ? s.skewness.toFixed(2) : "—"}</strong></span>
      </div>

      <svg viewBox="0 0 600 130" className="w-full max-w-2xl rounded border border-line bg-surface-2" role="img" aria-label={`${label} distribution histogram`}>
        {s.histogram.map((b, i) => {
          const bw = 540 / s.histogram.length;
          const bh = (b.count / maxC) * 88;
          return (
            <rect key={i} x={30 + i * bw + 1} y={102 - bh} width={Math.max(4, bw - 2)} height={bh} fill="var(--color-series-2)">
              <title>{`${formatValue(b.from, unit)} – ${formatValue(b.to, unit)}: ${b.count} geographies`}</title>
            </rect>
          );
        })}
        <line x1={30} y1={102} x2={570} y2={102} stroke="var(--color-axis)" />
        <text x={30} y={118} fill="var(--color-ink-2)" fontSize="10">{formatValue(s.min, unit)}</text>
        <text x={570} y={118} textAnchor="end" fill="var(--color-ink-2)" fontSize="10">{formatValue(s.max, unit)}</text>
      </svg>

      {d.outliers.length > 0 && (
        <div>
          <p className="font-semibold text-ink-2 mb-1">
            Robust Outliers ({d.outlier_rule ?? "|modified z| > 3.5"} · {d.outliers_total ?? d.outliers.length} total):
          </p>
          <div className="flex flex-wrap gap-1.5">
            {d.outliers.slice(0, 8).map((o) => (
              <Link
                key={o.geo_id}
                href={sel.href("/explore/", { geo: `${geoType}:${o.geo_id}` })}
                className="rounded border border-warn/40 bg-warn-soft px-2 py-0.5 text-[11px] text-warn hover:underline tabular"
              >
                {o.name ?? o.geo_id}: {formatValue(o.value, unit)} (z={o.modified_z.toFixed(1)})
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export function ServerRelationshipPanel({
  xMetric,
  xCat,
  yMetric,
  yCat,
  xLabel,
  yLabel,
  xUnit,
  yUnit,
  geoType,
  state,
  reliability,
  fallbackPoints,
}: {
  xMetric: string;
  xCat: string;
  yMetric: string;
  yCat: string;
  xLabel: string;
  yLabel: string;
  xUnit?: string | null;
  yUnit?: string | null;
  geoType: "state" | "county" | "metro";
  state: string | null;
  reliability: "exclude_unreliable" | "include_all";
  fallbackPoints: ScatterPoint[];
}) {
  const sel = useSelection();
  const tx = tokenOf(xMetric, xCat);
  const ty = tokenOf(yMetric, yCat);
  const res = useApi<Envelope<RelationshipAnalyticsData>>(
    tx !== ty
      ? apiUrl("/analytics/relationship", {
          x: tx,
          y: ty,
          geo_type: geoType,
          state,
          reliability,
          points: true,
          ...sel.apiParams,
        })
      : null,
  );

  if (tx === ty) return <p className="text-xs text-ink-2">Choose two distinct indicators to compute cross-market correlation.</p>;
  if (res.error && (res.error.status === 404 || res.error.code === "http_error")) {
    return fallbackPoints.length >= 30 ? (
      <CrossMarketScatter points={fallbackPoints} xLabel={xLabel} yLabel={yLabel} xUnit={xUnit} yUnit={yUnit} geoType={geoType} />
    ) : (
      <p className="text-xs text-ink-2">Cross-market correlation withheld below 30 geographies (minimum sample safeguard).</p>
    );
  }
  if (res.loading) return <p className="text-xs text-ink-2">Computing Pearson/Spearman correlation…</p>;
  if (!res.data) return null;

  const d = res.data.data;
  if (d.withheld || !d.association) {
    return (
      <p className="text-xs text-ink-2">
        Correlation withheld ({d.n} overlapping geographies; minimum {d.minimum_n} required: {d.withheld ?? "sample too small"}).
      </p>
    );
  }

  const pts: ScatterPoint[] = d.points.map((p) => ({
    geoId: p.geo_id,
    name: p.name ?? p.geo_id,
    x: p.x,
    y: p.y,
    active: sel.geo?.type === geoType && sel.geo.id === p.geo_id,
  }));

  return (
    <div className="space-y-2">
      {d.period_mismatch && (
        <p className="text-[11px] text-warn">
          <strong>Period mismatch:</strong> {d.period_mismatch}.
        </p>
      )}
      {d.association.pearson_r !== null && d.association.pearson_ci95 && (
        <p className="text-[11px] text-ink-2 tabular">
          Server Pearson r = <strong className="text-ink">{d.association.pearson_r.toFixed(3)}</strong> (95% Fisher-z CI{" "}
          {d.association.pearson_ci95[0].toFixed(3)} to {d.association.pearson_ci95[1].toFixed(3)}) · Spearman ρ ={" "}
          <strong className="text-ink">{d.association.spearman_rho?.toFixed(3) ?? "—"}</strong>
          {d.excluded_censored && (d.excluded_censored.x > 0 || d.excluded_censored.y > 0) && (
            <> · Capped excluded (x={d.excluded_censored.x}, y={d.excluded_censored.y})</>
          )}
        </p>
      )}
      <CrossMarketScatter points={pts} xLabel={xLabel} yLabel={yLabel} xUnit={xUnit} yUnit={yUnit} geoType={geoType} />
    </div>
  );
}
