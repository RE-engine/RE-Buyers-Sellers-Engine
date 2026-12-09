"use client";

import { useId, useState } from "react";
import type { DynamicProfilePoint } from "@/types/intelligence";

const W = 640;
const H = 220;
const M = { top: 14, right: 20, bottom: 28, left: 60 };

export function EventStudyChart({
  points,
  periodUnit,
  title,
}: {
  points: DynamicProfilePoint[];
  periodUnit: string;
  title: string;
}) {
  const [showTable, setShowTable] = useState(false);
  const id = useId();
  if (!points.length) {
    return <p className="text-sm text-ink-2">No dynamic event-time points available.</p>;
  }

  const ys = points.flatMap((p) => [p.ci_95_low * 100, p.ci_95_high * 100, p.abnormal_mean * 100, 0]);
  const lo = Math.min(...ys);
  const hi = Math.max(...ys);
  const pad = Math.max(0.25, (hi - lo) * 0.12);
  const yMin = lo - pad;
  const yMax = hi + pad;
  const xMin = points[0].event_time;
  const xMax = points[points.length - 1].event_time;

  const sx = (k: number) => M.left + (xMax === xMin ? (W - M.left - M.right) / 2 : ((k - xMin) / (xMax - xMin)) * (W - M.left - M.right));
  const sy = (v: number) => M.top + (1 - (v - yMin) / (yMax - yMin || 1)) * (H - M.top - M.bottom);

  const areaPath =
    `M${sx(points[0].event_time)},${sy(points[0].ci_95_high * 100)} ` +
    points.map((p) => `L${sx(p.event_time)},${sy(p.ci_95_high * 100)}`).join(" ") +
    " " +
    [...points].reverse().map((p) => `L${sx(p.event_time)},${sy(p.ci_95_low * 100)}`).join(" ") +
    " Z";

  const linePath = points
    .map((p, i) => `${i === 0 ? "M" : "L"}${sx(p.event_time)},${sy(p.abnormal_mean * 100)}`)
    .join(" ");

  return (
    <figure className="w-full" aria-labelledby={`${id}-title`}>
      <div className="flex items-baseline justify-between gap-2">
        <figcaption id={`${id}-title`} className="text-sm font-semibold">
          {title}
        </figcaption>
        <button type="button" className="text-xs text-accent underline" onClick={() => setShowTable((v) => !v)} aria-expanded={showTable}>
          {showTable ? "Show chart" : "Show table"}
        </button>
      </div>
      {showTable ? (
        <div className="mt-2 overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Event time ({periodUnit})</th>
                <th scope="col" className="num">Abnormal diff (%)</th>
                <th scope="col" className="num">95% CI (%)</th>
                <th scope="col" className="num">Treated mean (%)</th>
                <th scope="col" className="num">Control mean (%)</th>
              </tr>
            </thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.event_time}>
                  <td>{p.event_time === 0 ? "0 (t0)" : p.event_time}</td>
                  <td className="num">{(p.abnormal_mean * 100).toFixed(2)}%</td>
                  <td className="num">
                    {(p.ci_95_low * 100).toFixed(2)}% to {(p.ci_95_high * 100).toFixed(2)}%
                  </td>
                  <td className="num">{(p.treated_mean * 100).toFixed(2)}%</td>
                  <td className="num">{(p.control_mean * 100).toFixed(2)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="mt-1">
          <svg viewBox={`0 0 ${W} ${H}`} className="block w-full max-w-2xl" role="img" aria-label={`${title}: dynamic leads and lags chart`}>
            <line x1={M.left} x2={W - M.right} y1={sy(0)} y2={sy(0)} stroke="var(--color-axis)" strokeDasharray="4 3" />
            {points.some((p) => p.event_time === -1) && (
              <line x1={sx(-0.5)} x2={sx(-0.5)} y1={M.top} y2={H - M.bottom} stroke="var(--color-warn)" strokeDasharray="3 3" />
            )}
            <text x={M.left - 6} y={sy(yMax)} dy="0.8em" textAnchor="end" fontSize="11" fill="var(--color-ink-2)" className="tabular">
              {yMax.toFixed(1)}%
            </text>
            <text x={M.left - 6} y={sy(0)} dy="0.32em" textAnchor="end" fontSize="11" fill="var(--color-ink-2)" className="tabular">
              0.0%
            </text>
            <text x={M.left - 6} y={sy(yMin)} textAnchor="end" fontSize="11" fill="var(--color-ink-2)" className="tabular">
              {yMin.toFixed(1)}%
            </text>
            <path d={areaPath} fill="var(--color-axis)" opacity="0.65" />
            <path d={linePath} fill="none" stroke="var(--color-series-1)" strokeWidth="2.2" />
            {points.map((p) => (
              <g key={p.event_time}>
                <circle cx={sx(p.event_time)} cy={sy(p.abnormal_mean * 100)} r="3.5" fill="var(--color-series-1)" stroke="var(--color-surface)" strokeWidth="1.5" />
                <text x={sx(p.event_time)} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--color-ink-2)" className="tabular">
                  {p.event_time === 0 ? "t0" : p.event_time}
                </text>
              </g>
            ))}
          </svg>
          <p className="mt-1 text-xs text-ink-2">
            Shaded band is the 95% cross-event interval around the mean abnormal difference (normalized to 0 at k = -1). Vertical line separates pre-announcement periods from post-announcement periods (t0 onward).
          </p>
        </div>
      )}
    </figure>
  );
}
