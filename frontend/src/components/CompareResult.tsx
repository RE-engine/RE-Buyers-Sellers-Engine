import { ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { flagText, formatMoe, formatObservationValue, formatValue, missingReasonText, productName, reliabilityOf } from "@/lib/format";
import { geoKey, parseGeo } from "@/lib/selection";
import type { Comparison, Envelope } from "@/types/api";

export const MAX = 5;

export function parseGeoList(s: string | null): string[] {
  const out: string[] = [];
  for (const g of (s ?? "").split(",")) {
    const p = parseGeo(g.trim());
    if (p && !out.includes(geoKey(p)) && out.length < MAX) out.push(geoKey(p));
  }
  return out;
}

const SIG = (s: boolean | null) => (s === null ? "Cannot be tested (no margin of error)" : s ? "✓ Statistically different (90%)" : "≈ Not statistically different (90%)");

export function CompareResult({ env, metricName, unit }: { env: Envelope<Comparison>; metricName: string; unit: string }) {
  const d = env.data;
  const max = Math.max(...d.values.map((v) => Math.abs(v.value ?? 0) + (v.moe ?? 0)), 1);
  const name = (k: string) => d.values.find((v) => `${v.geo_type}:${v.geo_id}` === k)?.geo_name ?? k;
  const unreliableKeys = new Set(
    d.values
      .filter((v) => reliabilityOf(v.quality_flags, v.value, v.moe) === "unreliable")
      .map((v) => `${v.geo_type}:${v.geo_id}`),
  );
  return (
    <div className="space-y-4" data-testid="comparison">
      <p className="text-sm">
        <strong>{metricName}</strong> · {productName(d.product)} · release <code data-testid="comparison-release">{d.release_id}</code> · every market uses this one release
      </p>
      {unreliableKeys.size > 0 && (
        <Notice kind="warning" title="Contains statistically unreliable estimates (CV > 30%)">
          {unreliableKeys.size} market estimate{unreliableKeys.size === 1 ? "" : "s"} in this comparison exceed 30% coefficient of variation.
          Unreliable values and any pairwise difference tests involving them are flagged and should not drive market decisions.
        </Notice>
      )}
      <div className="panel overflow-hidden">
        <div className="overflow-x-auto">
          <table className="data" data-testid="comparison-table">
        <thead>
          <tr>
            <th scope="col">Market</th>
            <th scope="col">Period</th>
            <th scope="col" className="num">Value</th>
            <th scope="col" className="num">MOE (90%)</th>
            <th scope="col">Reliability</th>
            <th scope="col" className="w-1/4">
              <span className="sr-only">Bar with margin of error</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {d.values.map((v) => {
            const grade = reliabilityOf(v.quality_flags, v.value, v.moe);
            const isUnrel = grade === "unreliable";
            const flags = (v.quality_flags ?? []).map(flagText).filter((x): x is string => !!x);
            return (
              <tr key={`${v.geo_type}:${v.geo_id}`} className={isUnrel ? "opacity-75" : ""}>
                <th scope="row" className="!font-normal !text-ink">
                  {v.geo_name ?? v.geo_id}
                  {flags.length > 0 && (
                    <span className="block text-[10px] text-ink-2">{flags.slice(0, 2).join(" · ")}</span>
                  )}
                </th>
                <td>{v.period_label}</td>
                <td className={`num ${isUnrel ? "text-critical" : ""}`}>
                  {v.value === null ? (
                    <span data-testid="comparison-value" title={missingReasonText(v.missing_reason)}>Unavailable</span>
                  ) : (
                    <>
                      <span data-testid="comparison-value">{formatObservationValue(v.value, v.unit, v.quality_flags, v.metric_code)}</span>
                      {isUnrel && <span className="block text-[10px] text-critical">Unreliable (CV &gt; 30%)</span>}
                    </>
                  )}
                </td>
                <td className="num">{formatMoe(v.moe, v.unit) ?? "—"}</td>
                <td>
                  <ReliabilityBadge grade={grade} />
                </td>
                <td aria-hidden="true">
                  {v.value !== null && (
                    <div className="relative h-3">
                      <div className="absolute h-3 rounded-r bg-series-1" style={{ width: `${(Math.abs(v.value) / max) * 100}%` }} />
                      {v.moe !== null && (
                        <div
                          className="absolute top-1/2 h-px bg-ink"
                          style={{ left: `${(Math.max(0, Math.abs(v.value) - v.moe) / max) * 100}%`, width: `${((2 * v.moe) / max) * 100}%` }}
                        />
                      )}
                    </div>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
      </div>
      {d.differences.length > 0 && (
        <div className="panel overflow-hidden">
          <div className="overflow-x-auto">
            <table className="data">
          <caption className="mb-1 text-left text-sm font-semibold">Pairwise differences</caption>
          <thead>
            <tr>
              <th scope="col">Pair</th>
              <th scope="col" className="num">Difference</th>
              <th scope="col">Test</th>
            </tr>
          </thead>
          <tbody>
            {d.differences.map((p) => {
              const hasUnrel = unreliableKeys.has(p.a) || unreliableKeys.has(p.b);
              return (
                <tr key={`${p.a}-${p.b}`}>
                  <td>
                    {name(p.a)} − {name(p.b)}
                  </td>
                  <td className={`num ${hasUnrel ? "text-critical opacity-75" : ""}`}>
                    {formatValue(p.difference, unit === "percent" ? "percentage points" : unit)}
                  </td>
                  <td>
                    {p.overlap
                      ? "Not tested (areas overlap)"
                      : hasUnrel
                        ? `${SIG(p.significant_90)} — Caution: CV > 30% input`
                        : SIG(p.significant_90)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        </div>
        </div>
      )}
      {d.differences.some((p) => p.significant_90 === null && !p.overlap) && (
        <Notice kind="info">Values without a margin of error (administrative counts or derived values) cannot be tested for significance.</Notice>
      )}
      {d.differences.some((p) => p.overlap) && (
        <Notice kind="info">
          Some pairs share territory (for example a county and the metro or state containing it). Their estimates are not independent,
          so the significance test is not applied to them.
        </Notice>
      )}
      <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} excludedUndated={env.excluded_undated_releases} />
    </div>
  );
}
