"use client";

import Link from "next/link";
import { Async, useMetrics } from "@/components/Async";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { formatSignedPercent } from "@/lib/format";
import { useSelection, type GeoRef } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeoSegment } from "@/types/api";

/** Plain-language position of a standardized value: how far from the average of segmented peers, in SD. */
export function zText(z: number): string {
  const a = Math.abs(z);
  if (a < 0.25) return "about average";
  const size = a < 0.75 ? "somewhat" : a < 1.5 ? "well" : "far";
  return `${size} ${z > 0 ? "above" : "below"} average`;
}

export function SegmentPeers({ geo }: { geo: GeoRef }) {
  const sel = useSelection();
  const metrics = useMetrics();
  const supported = geo.type === "county" || geo.type === "metro";
  const sameState = sel.get("peer_state") === "1" && geo.type === "county";
  const r = useApi<Envelope<GeoSegment>>(
    supported ? apiUrl(`/geographies/${geo.type}/${geo.id}/segment`, { peers: 10, same_state: sameState || null, ...sel.apiParams }) : null,
  );
  if (!supported) return <p className="text-sm text-ink-2">Segments and peers are computed for counties and metros only.</p>;
  return (
    <Async state={r} empty="No segment for this market.">
      {(env) => {
        const d = env.data;
        return (
          <div className="space-y-3">
            <p className="text-sm">
              <strong>Segment {d.segment}</strong> of the{" "}
              <Link className="text-accent underline" href={sel.href("/segments/", { seg_geo: d.geo_type })}>
                {d.geo_type} segments
              </Link>{" "}
              · {d.segment_summary.description} · ACS release <code>{d.release_id}</code>
            </p>
            {!d.fitted && (
              <Notice kind="warning" title="Assigned, not fitted">
                At least one of this market&apos;s estimates is less reliable than CV 30%, so it was placed in the nearest group without shaping it.
              </Notice>
            )}
            <div className="grid gap-3 lg:grid-cols-2">
              <section aria-label="Feature profile" className="min-w-0 rounded-lg border border-line bg-surface p-3">
                <h2 className="mb-2 text-sm font-semibold">How this market compares</h2>
                <div className="overflow-x-auto">
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Measure</th>
                        <th scope="col">Position</th>
                        <th scope="col" className="num">
                          SD from mean
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(d.profile).map(([code, z]) => (
                        <tr key={code}>
                          <th scope="row">{metrics.name(code)}</th>
                          <td>{zText(z)}</td>
                          <td className="num">{formatSignedPercent(z, 2).slice(0, -1)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="mt-2 text-xs text-ink-2">
                  &ldquo;Average&rdquo; is the mean of the markets whose estimates were reliable enough to form the segments, which leaves out many small counties.
                </p>
              </section>
              <section aria-label="Similar markets" className="min-w-0 rounded-lg border border-line bg-surface p-3">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold">Most similar {d.geo_type === "county" ? "counties" : "metros"}</h2>
                  {geo.type === "county" && (
                    <label className="flex items-center gap-1 text-xs">
                      <input type="checkbox" checked={sameState} onChange={(e) => sel.update({ peer_state: e.target.checked ? "1" : null })} />
                      Same state only
                    </label>
                  )}
                </div>
                <div className="overflow-x-auto">
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Market</th>
                        <th scope="col" className="num">
                          Segment
                        </th>
                        <th scope="col" className="num">
                          Distance
                        </th>
                        {d.peer_robustness && (
                          <th scope="col" className="num">
                            <abbr title="Share of redraws within the ACS margins of error in which this market stays among the most similar">Robustness</abbr>
                          </th>
                        )}
                      </tr>
                    </thead>
                    <tbody>
                      {d.peers.map((p) => (
                        <tr key={p.geo_id}>
                          <td>
                            <button type="button" className="text-left text-accent underline" onClick={() => sel.update({ geo: `${d.geo_type}:${p.geo_id}` })}>
                              {p.name ?? p.geo_id}
                            </button>
                            {!p.fitted && <span className="ml-1 text-xs text-ink-2">(assigned)</span>}
                          </td>
                          <td className="num">{p.segment}</td>
                          <td className="num">{p.distance.toFixed(2)}</td>
                          {d.peer_robustness && <td className="num">{p.robustness == null ? "—" : `${Math.round(p.robustness * 100)}%`}</td>}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="mt-2 text-xs text-ink-2">Distance is in standard deviations across the nine features; smaller is more similar.</p>
                {d.peer_robustness && (
                  <p className={`mt-1 text-xs ${d.peer_robustness.mean < 0.5 ? "font-semibold text-ink" : "text-ink-2"}`} data-testid="peer-robustness">
                    Robustness: in {d.peer_robustness.draws} redraws of every market&apos;s estimates within their margins of error, a listed market stayed
                    among the most similar {Math.round(d.peer_robustness.mean * 100)}% of the time on average.
                    {d.peer_robustness.mean < 0.5 ? " Most of this list could change with survey noise alone: treat it as indicative only." : ""}
                  </p>
                )}
                <Link className="text-sm text-accent underline" href={sel.href("/compare/", { geos: [`${d.geo_type}:${d.geo_id}`, ...d.peers.slice(0, 2).map((p) => `${d.geo_type}:${p.geo_id}`)].join(",") })}>
                  Compare with the two closest
                </Link>
              </section>
            </div>
            <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
          </div>
        );
      }}
    </Async>
  );
}
