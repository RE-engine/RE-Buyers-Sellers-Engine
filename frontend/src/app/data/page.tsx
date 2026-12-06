"use client";

import { Async, useMetrics } from "@/components/Async";
import { QualityNotice } from "@/components/QualityNotice";
import { formatDate, productName, sourceName, GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import { summarizeReleases } from "@/lib/releases";
import type { Coverage, Envelope, Health, Release, SnapshotSummary } from "@/types/api";

export default function DataPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const health = useApi<Health>(apiUrl("/health"));
  const snaps = useApi<{ data: SnapshotSummary[] }>(apiUrl("/snapshots"));
  const sid = sel.snapshot ?? health.data?.current_snapshot ?? null;
  const rels = useApi<{ snapshot_id: string; data: Release[]; attribution: string[] }>(sid ? apiUrl(`/snapshots/${sid}/releases`) : null);
  const covMetric = sel.get("cov_metric") ?? "acs_median_home_value";
  const covGeo = sel.get("cov_geo") ?? "county";
  const cov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: covMetric, geo_type: covGeo, snapshot_id: sel.snapshot }));

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold">Data &amp; methods</h1>
      <section>
        <h2 className="mb-2 text-base font-semibold">Snapshots</h2>
        <Async state={snaps}>
          {(d) => (
            <table className="data bg-surface">
              <thead>
                <tr>
                  <th scope="col">Snapshot</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="num">Releases</th>
                  <th scope="col">Sources</th>
                  <th scope="col">View</th>
                </tr>
              </thead>
              <tbody>
                {d.data.map((s) => (
                  <tr key={s.snapshot_id}>
                    <td><code>{s.snapshot_id}</code></td>
                    <td>{s.current ? "Current" : "Earlier"} · {s.built ? "built" : "not built"}</td>
                    <td className="num">{s.releases}</td>
                    <td>{s.sources.map(sourceName).join(", ")}</td>
                    <td>
                      {s.built && (
                        <button type="button" className="text-accent underline" onClick={() => sel.update({ snapshot: s.current ? null : s.snapshot_id })}>
                          {(sel.snapshot ?? health.data?.current_snapshot) === s.snapshot_id ? "Viewing" : "View this snapshot"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Async>
      </section>
      <section>
        <h2 className="mb-2 text-base font-semibold">Source releases in {sid ? <code>{sid}</code> : "the snapshot"}</h2>
        <Async state={rels}>
          {(d) => (
            <>
              <table className="data bg-surface" data-testid="source-dates">
                <thead>
                  <tr>
                    <th scope="col">Source</th>
                    <th scope="col" className="num">Releases</th>
                    <th scope="col">Latest publication</th>
                    <th scope="col">Latest available from</th>
                    <th scope="col">Last retrieved</th>
                    <th scope="col" className="num">Unknown publication date</th>
                  </tr>
                </thead>
                <tbody>
                  {summarizeReleases(d.data).map((s) => (
                    <tr key={s.source}>
                      <td>{sourceName(s.source)}</td>
                      <td className="num">{s.releases}</td>
                      <td>{formatDate(s.latestPublished)}</td>
                      <td>{formatDate(s.latestAvailable)}</td>
                      <td>{formatDate(s.latestRetrieved)}</td>
                      <td className="num">{s.unknownDates}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-1 text-xs text-ink-2">Releases with an unknown publication date are excluded from any “available as of” view.</p>
              <QualityNotice attribution={d.attribution} />
            </>
          )}
        </Async>
      </section>
      <section>
        <h2 className="mb-2 text-base font-semibold">Coverage</h2>
        <div className="mb-2 flex flex-wrap gap-3">
          <label className="flex flex-col gap-1 text-xs text-ink-2">
            Measure
            <select className="max-w-[min(24rem,calc(100vw-2rem))] rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink" value={covMetric} onChange={(e) => sel.update({ cov_metric: e.target.value })}>
              {metrics.list.filter((m) => m.observations > 0).map((m) => (
                <option key={m.metric_code} value={m.metric_code}>{m.name}</option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-ink-2">
            Geography
            <select className="rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink" value={covGeo} onChange={(e) => sel.update({ cov_geo: e.target.value })}>
              {Object.entries(GEO_TYPE_LABEL).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </select>
          </label>
        </div>
        <Async state={cov}>
          {(env) => (
            <>
              <table className="data bg-surface">
                <thead>
                  <tr>
                    <th scope="col">Release</th>
                    <th scope="col">Product</th>
                    <th scope="col" className="num">Geographies in release</th>
                    <th scope="col" className="num">With a value</th>
                    <th scope="col" className="num">Of known geographies</th>
                    <th scope="col">Missing reasons</th>
                  </tr>
                </thead>
                <tbody>
                  {env.data.releases.map((r) => (
                    <tr key={`${r.release_id}-${r.product}`}>
                      <td><code>{r.release_id}</code></td>
                      <td>{productName(r.product)}</td>
                      <td className="num">{r.geographies.toLocaleString()}</td>
                      <td className="num">{r.available.toLocaleString()}</td>
                      <td className="num">{env.data.known_geographies ? `${((100 * r.available) / env.data.known_geographies).toFixed(1)}%` : "—"}</td>
                      <td>{(r.missing_reasons ?? []).join(", ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <QualityNotice notes={env.notes} />
            </>
          )}
        </Async>
      </section>
      <section>
        <h2 className="mb-2 text-base font-semibold">Metric definitions</h2>
        <p className="mb-2 text-sm text-ink-2">All definitions are proposed until the owner approves them (decision 0001).</p>
        <div className="overflow-x-auto">
          <table className="data bg-surface">
            <thead>
              <tr>
                <th scope="col">Measure</th>
                <th scope="col">Source</th>
                <th scope="col">Unit</th>
                <th scope="col">Universe</th>
                <th scope="col">Type</th>
                <th scope="col">Status</th>
                <th scope="col">Caveat</th>
              </tr>
            </thead>
            <tbody>
              {metrics.list.map((m) => (
                <tr key={m.metric_code}>
                  <td>
                    {m.name}
                    <span className="block text-[11px] text-ink-2"><code>{m.metric_code}</code></span>
                  </td>
                  <td>{m.source ? sourceName(m.source) : "—"}</td>
                  <td>{m.unit ?? "—"}</td>
                  <td>{m.universe ?? "—"}</td>
                  <td>{m.observation_type ?? "—"}{m.label === "inferred_proxy" ? " (proxy)" : ""}</td>
                  <td>{m.status.replaceAll("_", " ")}</td>
                  <td className="text-xs">{m.caveat ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="space-y-2 text-sm">
        <h2 className="text-base font-semibold">Methods in brief</h2>
        <ul className="list-disc space-y-1 pl-5">
          <li>Missing values are null with a reason (not published, suppressed, unaggregatable, zero denominator), never zero.</li>
          <li>ACS estimates carry 90% margins of error. Reliability uses the coefficient of variation: ≤15% reliable, 15–30% use with caution, &gt;30% unreliable (proposed policy).</li>
          <li>Comparisons use one common release for all markets and test differences at 90% confidence.</li>
          <li>Time series never join different products, geography vintages or Population Estimates vintages.</li>
          <li>The “available as of” date replays what was published by then; releases with unknown publication dates are excluded.</li>
          <li>Forecasts are walk-forward backtested against naive baselines; all are experimental.</li>
        </ul>
      </section>
    </div>
  );
}
