"use client";

import { useId, useState } from "react";
import { formatSignedPercent } from "@/lib/format";
import type { PremiumDistrictRow } from "@/types/intelligence";

const W = 640;
const ROW_H = 26;
const M = { top: 18, right: 32, bottom: 26, left: 220 };

export function PremiumChart({
  districts,
  title,
}: {
  districts: PremiumDistrictRow[];
  title: string;
}) {
  const [showTable, setShowTable] = useState(false);
  const id = useId();
  const top = districts.slice(0, 16);
  if (!top.length) {
    return <p className="text-sm text-ink-2">No comparable districts available for differential visualization.</p>;
  }

  const xs = top.flatMap((d) => [d.uncertainty_90_pct[0], d.uncertainty_90_pct[1], d.residual_pct, 0]);
  const xMin = Math.min(...xs) - 5;
  const xMax = Math.max(...xs) + 5;
  const H = M.top + M.bottom + top.length * ROW_H;
  const sx = (v: number) => M.left + ((v - xMin) / (xMax - xMin || 1)) * (W - M.left - M.right);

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
                <th scope="col">District</th>
                <th scope="col">Market</th>
                <th scope="col" className="num">Actual median</th>
                <th scope="col" className="num">Control-expected</th>
                <th scope="col" className="num">Residual diff</th>
                <th scope="col" className="num">90% uncertainty</th>
              </tr>
            </thead>
            <tbody>
              {top.map((d) => (
                <tr key={d.geo_id}>
                  <td>{d.district_name ?? d.geo_id}</td>
                  <td>{d.market_id}</td>
                  <td className="num">${d.actual_home_value_usd.toLocaleString()}</td>
                  <td className="num">${d.expected_home_value_usd.toLocaleString()}</td>
                  <td className="num">
                    {formatSignedPercent(d.residual_pct)}
                  </td>
                  <td className="num">
                    {d.uncertainty_90_pct[0].toFixed(1)}% to {d.uncertainty_90_pct[1].toFixed(1)}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="mt-1 overflow-x-auto">
          <svg viewBox={`0 0 ${W} ${H}`} className="block w-full max-w-2xl" role="img" aria-label={`${title}: residual home-value differentials with 90% uncertainty intervals`}>
            <line x1={sx(0)} x2={sx(0)} y1={M.top} y2={H - M.bottom} stroke="var(--color-axis)" strokeDasharray="4 3" />
            <text x={sx(0)} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--color-ink-2)">
              0% (within-market expected)
            </text>
            {top.map((d, idx) => {
              const y = M.top + idx * ROW_H + ROW_H / 2;
              const xLo = sx(d.uncertainty_90_pct[0]);
              const xHi = sx(d.uncertainty_90_pct[1]);
              const xPt = sx(d.residual_pct);
              const label = (d.district_name ?? d.geo_id).slice(0, 30);
              return (
                <g key={d.geo_id}>
                  <text x={M.left - 8} y={y} dy="0.32em" textAnchor="end" fontSize="11" fill="var(--color-ink)">
                    {label}
                  </text>
                  <line x1={xLo} x2={xHi} y1={y} y2={y} stroke="var(--color-series-1)" strokeOpacity="0.45" strokeWidth="2.5" />
                  <circle cx={xPt} cy={y} r="4" fill={d.residual_pct >= 0 ? "var(--color-series-1)" : "var(--color-series-2)"} />
                </g>
              );
            })}
          </svg>
          <p className="mt-1 text-xs text-ink-2">
            Horizontal bars show 90% combined uncertainty (regression residual RMSE + ACS home-value MOE). Reflects descriptive within-market variation after income, tenure, vacancy and household-structure controls — not a causal school quality premium.
          </p>
        </div>
      )}
    </figure>
  );
}
