"use client";

import { useEffect, useId, useRef, useState } from "react";
import { formatDate, formatMoe, formatValue, missingReasonText, productName } from "@/lib/format";
import type { SeriesSegment } from "@/types/api";

export interface ForecastPoint {
  date: string;
  label: string;
  point: number | null;
  lower: number | null;
  upper: number | null;
}

const H = 240;
const DENSE = 40; // above this many points per segment, markers are hidden and only hover targets remain
const M = { top: 12, right: 16, bottom: 28, left: 64 };
const SLOTS = ["var(--color-series-1)", "var(--color-series-2)", "var(--color-series-3)"];
// Grayscale palette: each series also differs by dash pattern and marker shape (filled circle, open circle, square).
const DASHES = [undefined, "7 3", "2 3"];

/** Series marker: slot 0 filled circle, slot 1 open circle, slot 2 filled square. */
function Marker({ cx, cy, r, slot, color }: { cx: number; cy: number; r: number; slot: number; color: string }) {
  if (slot === 2) return <rect x={cx - r} y={cy - r} width={2 * r} height={2 * r} fill={color} stroke="var(--color-surface)" strokeWidth="1" />;
  return <circle cx={cx} cy={cy} r={r} fill={slot === 1 ? "var(--color-surface)" : color} stroke={slot === 1 ? color : "var(--color-surface)"} strokeWidth={slot === 1 ? 1.75 : 2} />;
}

const t = (iso: string) => new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso).getTime();

/** "Nice" tick values covering [lo, hi]. */
export function niceTicks(lo: number, hi: number, n = 5): number[] {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [];
  if (lo === hi) {
    const pad = Math.abs(lo) * 0.05 || 1;
    lo -= pad;
    hi += pad;
  }
  const raw = (hi - lo) / n;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((s) => s * mag).find((s) => s >= raw) ?? raw;
  const out = [];
  const end = Math.ceil(hi / step - 1e-9) * step; // the last tick is at or above the maximum, so nothing is clipped
  for (let v = Math.floor(lo / step + 1e-9) * step; v <= end + step * 1e-9; v += step) out.push(Number(v.toPrecision(12)));
  return out;
}

interface Hover {
  x: number;
  y: number;
  lines: string[];
}

/**
 * Time series with one line per segment (product + geography vintage). Segments are never joined, so a boundary
 * change or a different survey product shows as a gap. MOE whiskers and forecast intervals share the value axis.
 */
export function LineChart({
  segments,
  unit,
  title,
  forecast,
  forecastLabel = "Forecast (80% interval)",
  connected = true,
}: {
  segments: SeriesSegment[];
  unit: string;
  title: string;
  forecast?: ForecastPoint[];
  forecastLabel?: string;
  /** false when horizons come from different models: show each interval on its own, not one trajectory. */
  connected?: boolean;
}) {
  const [hover, setHover] = useState<Hover | null>(null);
  const [table, setTable] = useState(false);
  const [W, setW] = useState(640);
  const box = useRef<HTMLDivElement>(null);
  const id = useId();
  // Draw at the container's pixel width so text and strokes keep their real size at any width.
  useEffect(() => {
    if (!box.current || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(320, Math.round(e.contentRect.width))));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, [table]);
  const products = [...new Set(segments.map((s) => s.product))];
  const slot = (p: string) => Math.max(0, products.indexOf(p)) % SLOTS.length;
  const color = (p: string) => SLOTS[slot(p)];
  const dash = (p: string) => DASHES[slot(p)];
  const pts = segments.flatMap((s) => s.points);
  const fc = (forecast ?? []).filter((f) => f.point !== null);

  const ys: number[] = [];
  for (const p of pts) {
    if (p.value === null) continue;
    ys.push(p.value - (p.moe ?? 0), p.value + (p.moe ?? 0));
  }
  for (const f of fc) ys.push(...[f.point, f.lower, f.upper].filter((v): v is number => v !== null));
  const xs = [...pts.map((p) => t(p.period_end)), ...fc.map((f) => t(f.date))];

  if (!ys.length || !xs.length) {
    return <p className="text-sm text-ink-2">No published values to chart for {title}.</p>;
  }
  const ticks = niceTicks(Math.min(...ys), Math.max(...ys));
  const [y0, y1] = [ticks[0], ticks[ticks.length - 1]];
  const [x0, x1] = [Math.min(...xs), Math.max(...xs)];
  const sx = (v: number) => M.left + (x1 === x0 ? (W - M.left - M.right) / 2 : ((v - x0) / (x1 - x0)) * (W - M.left - M.right));
  const sy = (v: number) => M.top + (1 - (v - y0) / (y1 - y0 || 1)) * (H - M.top - M.bottom);
  const years = niceTicks(new Date(x0).getUTCFullYear(), new Date(x1).getUTCFullYear(), 6).filter((y) => Number.isInteger(y));

  const dense = segments.some((s) => s.points.length > DENSE);
  const lastHist = segments.length ? segments[segments.length - 1].points.filter((p) => p.value !== null).at(-1) : undefined;

  return (
    <figure className="w-full" aria-labelledby={`${id}-title`}>
      <div className="flex items-baseline justify-between gap-2">
        <figcaption id={`${id}-title`} className="text-sm font-semibold">
          {title}
        </figcaption>
        <button type="button" className="text-xs text-accent underline" onClick={() => setTable((v) => !v)} aria-expanded={table}>
          {table ? "Show chart" : "Show table"}
        </button>
      </div>
      {(products.length > 1 || fc.length > 0) && (
        <ul className="mt-1 flex flex-wrap gap-3 text-xs text-ink-2" aria-label="Legend">
          {products.map((p) => (
            <li key={p} className="flex items-center gap-1">
              <svg className="swatch" width="22" height="8" aria-hidden="true">
                <line x1="0" x2="22" y1="4" y2="4" stroke={color(p)} strokeWidth="2" strokeDasharray={dash(p)} />
                <Marker cx={11} cy={4} r={3} slot={slot(p)} color={color(p)} />
              </svg>
              {productName(p)}
            </li>
          ))}
          {fc.length > 0 && (
            <li className="flex items-center gap-1">
              <span className="swatch inline-block h-2 w-4 border border-dashed border-warn bg-warn/25" aria-hidden="true" />
              {forecastLabel}
            </li>
          )}
        </ul>
      )}
      {table ? (
        <div className="mt-2 max-h-72 overflow-auto">
          <table className="data">
            <thead>
              <tr>
                <th>Period</th>
                <th>Product</th>
                <th>Geography vintage</th>
                <th className="num">Value</th>
                <th className="num">MOE (90%)</th>
                <th>Release</th>
              </tr>
            </thead>
            <tbody>
              {segments.flatMap((s) =>
                s.points.map((p) => (
                  <tr key={`${s.product}-${s.geo_vintage}-${p.period_end}`}>
                    <td>{p.period_label}</td>
                    <td>{productName(s.product)}</td>
                    <td>{s.geo_vintage}</td>
                    <td className="num">{p.value === null ? `Unavailable (${missingReasonText(p.missing_reason)})` : formatValue(p.value, unit)}</td>
                    <td className="num">{formatMoe(p.moe, unit) ?? "—"}</td>
                    <td>{p.release_id}</td>
                  </tr>
                )),
              )}
              {fc.map((f) => (
                <tr key={`fc-${f.date}`}>
                  <td>{f.label}</td>
                  <td>Forecast</td>
                  <td />
                  <td className="num">{formatValue(f.point, unit)}</td>
                  <td className="num">
                    {formatValue(f.lower, unit)} – {formatValue(f.upper, unit)}
                  </td>
                  <td>experimental</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="relative mt-1" ref={box}>
          <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="block max-w-full" role="img" aria-label={`${title}: line chart; use Show table for values`}>
            {ticks.map((v) => (
              <g key={v}>
                <line x1={M.left} x2={W - M.right} y1={sy(v)} y2={sy(v)} stroke="var(--color-line)" />
                <text x={M.left - 6} y={sy(v)} dy="0.32em" textAnchor="end" fontSize="11" fill="var(--color-ink-2)" className="tabular">
                  {formatValue(v, unit)}
                </text>
              </g>
            ))}
            <line x1={M.left} x2={W - M.right} y1={H - M.bottom} y2={H - M.bottom} stroke="var(--color-axis)" />
            {years.map((y) => {
              const x = sx(Date.UTC(y, 0, 1));
              return x >= M.left - 1 && x <= W - M.right + 1 ? (
                <text key={y} x={x} y={H - M.bottom + 16} textAnchor="middle" fontSize="11" fill="var(--color-ink-2)">
                  {y}
                </text>
              ) : null;
            })}
            {fc.length > 0 && lastHist && connected && (
              <g aria-hidden="true">
                <path
                  d={
                    `M${sx(t(lastHist.period_end))},${sy(lastHist.value!)} ` +
                    fc.map((f) => `L${sx(t(f.date))},${sy(f.upper ?? f.point!)}`).join(" ") +
                    " " +
                    [...fc].reverse().map((f) => `L${sx(t(f.date))},${sy(f.lower ?? f.point!)}`).join(" ") +
                    " Z"
                  }
                  fill="var(--color-warn)"
                  fillOpacity="0.22"
                />
                <path
                  d={`M${sx(t(lastHist.period_end))},${sy(lastHist.value!)} ` + fc.map((f) => `L${sx(t(f.date))},${sy(f.point!)}`).join(" ")}
                  fill="none"
                  stroke="var(--color-warn)"
                  strokeWidth="2.2"
                  strokeDasharray="5 4"
                />
              </g>
            )}
            {!connected &&
              fc.map((f) => (
                <rect
                  key={`iv-${f.date}`}
                  aria-hidden="true"
                  x={sx(t(f.date)) - 5}
                  width="10"
                  y={sy(f.upper ?? f.point!)}
                  height={Math.max(1, sy(f.lower ?? f.point!) - sy(f.upper ?? f.point!))}
                  rx="3"
                  fill="var(--color-warn)"
                  fillOpacity="0.22"
                  stroke="var(--color-warn)"
                  strokeDasharray="3 2"
                />
              ))}
            {segments.map((s) => {
              const valid = s.points.filter((p) => p.value !== null);
              const d = valid.map((p, i) => `${i ? "L" : "M"}${sx(t(p.period_end))},${sy(p.value!)}`).join(" ");
              return (
                <g key={`${s.product}-${s.geo_vintage}`}>
                  {valid.length > 1 && <path d={d} fill="none" stroke={color(s.product)} strokeWidth="2" strokeDasharray={dash(s.product)} />}
                  {valid.map((p) =>
                    p.moe ? (
                      <line
                        key={`m${p.period_end}`}
                        x1={sx(t(p.period_end))}
                        x2={sx(t(p.period_end))}
                        y1={sy(p.value! - p.moe)}
                        y2={sy(p.value! + p.moe)}
                        stroke={color(s.product)}
                        strokeOpacity="0.5"
                        strokeWidth="1.5"
                      />
                    ) : null,
                  )}
                </g>
              );
            })}
            {/* Markers after lines so hit targets sit on top; each is keyboard-focusable. */}
            {segments.flatMap((s) =>
              s.points
                .filter((p) => p.value !== null)
                .map((p) => {
                  const cx = sx(t(p.period_end));
                  const cy = sy(p.value!);
                  const lines = [
                    `${p.period_label} · ${productName(s.product)}`,
                    formatValue(p.value, unit) + (p.moe ? ` ${formatMoe(p.moe, unit)}` : ""),
                    `Release ${p.release_id} · ${s.geo_vintage}`,
                    `Available ${formatDate(p.available_from)}`,
                  ];
                  return (
                    <g
                      key={`p-${s.product}-${s.geo_vintage}-${p.period_end}`}
                      tabIndex={0}
                      role="img"
                      aria-label={lines.join(", ")}
                      onMouseEnter={() => setHover({ x: cx, y: cy, lines })}
                      onMouseLeave={() => setHover(null)}
                      onFocus={() => setHover({ x: cx, y: cy, lines })}
                      onBlur={() => setHover(null)}
                    >
                      <circle cx={cx} cy={cy} r={dense ? 6 : 12} fill="transparent" />
                      {!dense && <Marker cx={cx} cy={cy} r={4} slot={slot(s.product)} color={color(s.product)} />}
                    </g>
                  );
                }),
            )}
            {fc.map((f) => {
              const cx = sx(t(f.date));
              const cy = sy(f.point!);
              const lines = [`${f.label} (forecast)`, formatValue(f.point, unit), `80% interval ${formatValue(f.lower, unit)} – ${formatValue(f.upper, unit)}`];
              return (
                <g
                  key={`f-${f.date}`}
                  tabIndex={0}
                  role="img"
                  aria-label={lines.join(", ")}
                  onMouseEnter={() => setHover({ x: cx, y: cy, lines })}
                  onMouseLeave={() => setHover(null)}
                  onFocus={() => setHover({ x: cx, y: cy, lines })}
                  onBlur={() => setHover(null)}
                >
                  <circle cx={cx} cy={cy} r="12" fill="transparent" />
                  <circle cx={cx} cy={cy} r="4" fill="var(--color-surface)" stroke="var(--color-warn)" strokeWidth="2" />
                </g>
              );
            })}
            {hover && dense && <circle cx={hover.x} cy={hover.y} r="4" fill="var(--color-series-1)" stroke="var(--color-surface)" strokeWidth="2" pointerEvents="none" />}
          </svg>
          {hover && (
            <div
              role="tooltip"
              className="pointer-events-none absolute z-10 rounded-md border border-line bg-surface px-2 py-1 text-xs shadow"
              style={{ left: `${(hover.x / W) * 100}%`, top: `${(hover.y / H) * 100}%`, transform: "translate(-50%, calc(-100% - 10px))" }}
            >
              {hover.lines.map((l, i) => (
                <div key={l} className={i === 1 ? "font-semibold" : "text-ink-2"}>
                  {l}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
      {!connected && fc.length > 0 && (
        <p className="mt-1 text-xs text-ink-2">Each horizon uses its own selected model, so the forecasts are separate points, not one path.</p>
      )}
      {segments.length > products.length && (
        <p className="mt-1 text-xs text-ink-2">
          Gaps mark geography boundary changes ({[...new Set(segments.map((s) => s.geo_vintage))].join(", ")}); values across them are not
          comparable and are not joined.
        </p>
      )}
    </figure>
  );
}
