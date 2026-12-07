"use client";

import { Async, useMetrics } from "@/components/Async";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { formatValue } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, Segments } from "@/types/api";

const UNITS: Record<string, string> = {
  acs_median_home_value: "USD",
  acs_median_household_income: "USD",
  acs_population: "persons",
};

export default function SegmentsPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const geoType = sel.get("seg_geo") === "metro" ? "metro" : "county";
  // Medians over every member, or over the members that formed the groups (no estimate with CV above 30%).
  const fittedOnly = sel.get("seg_medians") === "fitted";
  const r = useApi<Envelope<Segments>>(apiUrl("/segments", { geo_type: geoType, ...sel.apiParams }));
  const control = "rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink";

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Market segments</h1>
      <label className="flex w-fit flex-col gap-1 text-xs text-ink-2">
        Geography
        <select className={control} value={geoType} onChange={(e) => sel.update({ seg_geo: e.target.value })}>
          <option value="county">Counties</option>
          <option value="metro">Metros</option>
        </select>
      </label>
      <label className="flex w-fit flex-col gap-1 text-xs text-ink-2">
        Medians over
        <select className={control} value={fittedOnly ? "fitted" : "all"} onChange={(e) => sel.update({ seg_medians: e.target.value === "fitted" ? "fitted" : null })}>
          <option value="all">All member markets</option>
          <option value="fitted">Markets that formed the groups</option>
        </select>
      </label>
      <Async state={r} empty="No segments in this snapshot.">
        {(env) => {
          const d = env.data;
          const pick = d.candidates.find((c) => c.k === d.k)!;
          return (
            <div className="space-y-3">
              <Notice kind={d.structure === "weak" || d.structure === "no_substantial_structure" ? "warning" : "info"} title={`${d.k} segments · separation: ${d.structure.replaceAll("_", " ")}`}>
                {d.structure_text} Silhouette {pick.silhouette.toFixed(2)}; subsample stability (adjusted Rand) {pick.stability_mean_ari.toFixed(2)}
                {d.stable ? "" : ", below the 0.75 stability threshold"}. ACS release <code>{d.release_id}</code>. {d.n_fit.toLocaleString()} markets formed the groups,{" "}
                {d.n_assigned_low_reliability.toLocaleString()} with less reliable estimates were assigned to the nearest group, and{" "}
                {d.n_without_segment.toLocaleString()} lack a feature and have no segment.
              </Notice>
              <div className="overflow-x-auto">
                <table className="data" aria-label="Segment medians">
                  <caption className="text-left text-sm font-semibold">{fittedOnly ? "Median of the markets that formed each group" : "Median of member markets"}</caption>
                  <thead>
                    <tr>
                      <th scope="col">Measure</th>
                      {d.segments.map((s) => (
                        <th key={s.segment} scope="col" className="num">
                          Segment {s.segment}
                          <span className="block font-normal text-ink-2">
                            {s.members.toLocaleString()} markets, {s.fitted_members.toLocaleString()} formed the group
                          </span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <th scope="row">Summary</th>
                      {d.segments.map((s) => (
                        <td key={s.segment} className="text-xs">
                          {s.description}
                        </td>
                      ))}
                    </tr>
                    {d.features.map((f) => (
                      <tr key={f}>
                        <th scope="row">{metrics.name(f)}</th>
                        {d.segments.map((s) => (
                          <td key={s.segment} className="num">
                            {formatValue((fittedOnly ? s.fitted_medians : s.medians)?.[f] ?? null, UNITS[f] ?? "percent")}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <details className="rounded-lg border border-line bg-surface p-3">
                <summary className="cursor-pointer text-sm font-medium">How the number of segments was chosen</summary>
                <p className="mt-2 text-xs text-ink-2">
                  Among k with mean stability at least 0.75, the highest silhouette wins. Silhouette above 0.5 means reasonably separated groups; 0.25 or less means no
                  substantial structure. Lower Davies–Bouldin is better.
                </p>
                <table className="data mt-2">
                  <thead>
                    <tr>
                      <th scope="col" className="num">k</th>
                      <th scope="col" className="num">Silhouette</th>
                      <th scope="col" className="num">Davies–Bouldin</th>
                      <th scope="col" className="num">Stability (mean ARI)</th>
                      <th scope="col" className="num">Stability (10th pct.)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.candidates.map((c) => (
                      <tr key={c.k} aria-current={c.k === d.k ? "true" : undefined} className={c.k === d.k ? "font-semibold" : undefined}>
                        <td className="num">{c.k}{c.k === d.k ? " (chosen)" : ""}</td>
                        <td className="num">{c.silhouette.toFixed(3)}</td>
                        <td className="num">{c.davies_bouldin.toFixed(2)}</td>
                        <td className="num">{c.stability_mean_ari.toFixed(3)}</td>
                        <td className="num">{c.stability_p10_ari.toFixed(3)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
              <p className="text-sm text-ink-2">Open a market profile&apos;s Peers tab to see its segment and the most similar markets.</p>
              <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
            </div>
          );
        }}
      </Async>
    </div>
  );
}
