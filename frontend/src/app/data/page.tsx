"use client";

import Link from "next/link";
import { useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatDate, productName, sourceName, GEO_TYPE_LABEL } from "@/lib/format";
import { NATIONWIDE_SOURCE_REGISTRY } from "@/lib/nationwideCatalog";
import { summarizeReleases } from "@/lib/releases";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Coverage, DataQualityResponse, Envelope, FreshnessData, Health, QualityState, Release, SnapshotSummary } from "@/types/api";
import { EvidenceBadge } from "@/components/Intel";

function daysSince(iso: string | null): string {
  if (!iso) return "Unknown";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso);
  if (Number.isNaN(d.getTime())) return "—";
  const diff = Math.round((Date.now() - d.getTime()) / 86_400_000);
  if (diff < 0) return `Scheduled (${iso.slice(0, 10)})`;
  if (diff === 0) return "Today";
  return `${diff.toLocaleString()} d ago`;
}

export default function DataPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const [metricSearch, setMetricSearch] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [releaseSearch, setReleaseSearch] = useState("");
  const [qualityStateFilter, setQualityStateFilter] = useState<QualityState | "">("");
  const [qualityGeoFilter, setQualityGeoFilter] = useState<string>("");

  const health = useApi<Health>(apiUrl("/health"));
  const snaps = useApi<{ data: SnapshotSummary[] }>(apiUrl("/snapshots"));
  const sid = sel.snapshot ?? health.data?.current_snapshot ?? null;
  const rels = useApi<{ snapshot_id: string; data: Release[]; attribution: string[] }>(sid ? apiUrl(`/snapshots/${sid}/releases`) : null);
  const freshness = useApi<Envelope<FreshnessData>>(apiUrl("/data/freshness", { snapshot_id: sel.snapshot }));
  const quality = useApi<Envelope<DataQualityResponse>>(
    apiUrl("/data/quality", {
      snapshot_id: sel.snapshot,
      state: qualityStateFilter || null,
      geo_type: qualityGeoFilter || null,
    }),
  );
  const covMetric = sel.get("cov_metric") ?? "acs_median_home_value";
  const covGeo = sel.get("cov_geo") ?? "county";
  const cov = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: covMetric, geo_type: covGeo, snapshot_id: sel.snapshot }));

  const metricSources = [...new Set(metrics.list.map((m) => m.source).filter((x): x is string => !!x))].sort();
  const metricStatuses = [...new Set(metrics.list.map((m) => m.status))].sort();
  const filteredMetrics = metrics.list.filter((m) => {
    if (sourceFilter && m.source !== sourceFilter) return false;
    if (statusFilter && m.status !== statusFilter) return false;
    if (!metricSearch.trim()) return true;
    const q = metricSearch.trim().toLowerCase();
    return m.name.toLowerCase().includes(q) || m.metric_code.toLowerCase().includes(q) || (m.caveat ?? "").toLowerCase().includes(q);
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Data Operations, Freshness &amp; Methodology</h1>
          <p className="text-xs text-ink-2">
            Snapshot health, source freshness SLAs, credential readiness, governance restrictions, release hashes, and metric definitions.
          </p>
        </div>
        <Link href={sel.href("/coverage/")} className="btn-primary font-semibold text-xs">
          Open 50-State Coverage Command Center →
        </Link>
      </div>

      {/* Snapshot Health, Governance Statuses & Missing-Data Legend */}
      <section className="grid gap-3 md:grid-cols-3" aria-label="Platform data health and governance status">
        <div className="kpi-tile space-y-1">
          <p className="kpi-label">Snapshot Health</p>
          <p className={`kpi-value ${health.data?.data_status === "ready" ? "text-good" : "text-warn"}`}>
            {health.data ? health.data.data_status.toUpperCase() : "CHECKING"}
          </p>
          <p className="text-[11px] text-ink-2">
            Snapshot <code>{sid ?? "—"}</code> · {metrics.list.filter((m) => m.observations > 0).length} populated / {metrics.list.length} catalogued metrics
          </p>
        </div>

        <div className="kpi-tile space-y-1 text-xs">
          <p className="kpi-label">Restricted &amp; Unavailable Datasets</p>
          <ul className="space-y-0.5 text-[11px] text-ink-2 pt-0.5">
            <li><strong className="text-warn">Gated (Owner 18):</strong> Realtor.com active listing/DOM/inventory</li>
            <li><strong className="text-warn">Research Gate (D1–D5):</strong> Corporate expansion requires <code>RE_RESEARCH_PREVIEW=1</code></li>
            <li><strong className="text-warn">Deferred (D1–D3/B3):</strong> School scores &amp; attendance zones</li>
            <li><strong className="text-na">Unsupported:</strong> ZCTA/ZIP polygons &amp; individual parcel sales</li>
          </ul>
        </div>

        <div className="kpi-tile space-y-1 text-xs">
          <p className="kpi-label">Missing &amp; Uncertainty Semantics</p>
          <ul className="space-y-0.5 text-[11px] text-ink-2 pt-0.5">
            <li><span className="text-good font-semibold">● CV ≤ 15%</span> Reliable · <span className="text-warn font-semibold">◐ 15–30%</span> Caution · <span className="text-critical font-semibold">○ &gt;30%</span> Unreliable</li>
            <li>Null values carry <code>missing_reason</code> (<code>not_published</code>, <code>unaggregatable</code>, <code>suppressed_by_source</code>, <code>not_computable</code>) — never shown as <code>0</code>.</li>
          </ul>
        </div>
      </section>

      {/* Snapshots & Reproducibility */}
      <section className="panel overflow-hidden">
        <div className="panel-header">
          <h2 id="snapshots" className="panel-title scroll-mt-28">Immutable Snapshots &amp; Reproducibility</h2>
          {sid && (
            <span className="text-xs text-ink-2">
              Active snapshot: <code className="text-ink">{sid}</code>
              {sel.asOf && <> · replay cutoff <code>{sel.asOf}</code></>}
            </span>
          )}
        </div>
        <Async state={snaps}>
          {(d) => (
            <div className="overflow-x-auto">
              <table className="data">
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
            </div>
          )}
        </Async>
      </section>

      {/* Automated Policy Freshness Monitor (/api/v1/data/freshness) */}
      <section className="panel overflow-hidden" aria-label="Automated data freshness monitor">
        <div className="panel-header">
          <h2 id="freshness" className="panel-title scroll-mt-28">Policy Freshness Monitor (<code>/api/v1/data/freshness</code>)</h2>
          {freshness.data && (
            <span className="text-xs text-ink-2">
              Checked on {freshness.data.data.checked_on} ·{" "}
              <strong className="text-good">{freshness.data.data.summary.fresh} fresh</strong> ·{" "}
              {freshness.data.data.summary.stale_period} stale · {freshness.data.data.summary.refresh_overdue} overdue ·{" "}
              {freshness.data.data.summary.missing} missing/gated
            </span>
          )}
        </div>
        <div className="p-3">
          {freshness.error && (freshness.error.status === 404 || freshness.error.code === "http_error") ? (
            <Notice kind="info" title="Automated freshness monitor pending backend merge">
              <code>GET /api/v1/data/freshness</code> is implemented on <code>alex/backend-intelligence</code> and becomes active once merged into{" "}
              <code>alex/development</code>. Release publication and retrieval timestamps are available in the Source Releases table below.
            </Notice>
          ) : (
            <Async state={freshness}>
              {(env) => (
                <div className="space-y-2">
                  <div className="overflow-x-auto">
                    <table className="data">
                      <thead>
                        <tr>
                          <th scope="col">Source</th>
                          <th scope="col">Status</th>
                          <th scope="col">Cadence</th>
                          <th scope="col">Latest Period</th>
                          <th scope="col" className="num">Period Age</th>
                          <th scope="col">Last Retrieved</th>
                          <th scope="col" className="num">Retrieval Age</th>
                        </tr>
                      </thead>
                      <tbody>
                        {env.data.sources.map((s) => (
                          <tr key={s.source_id}>
                            <td className="font-medium">{sourceName(s.source_id)}</td>
                            <td>
                              <span
                                className={`rounded px-1.5 py-0.5 text-[11px] font-semibold uppercase ${
                                  s.status === "fresh"
                                    ? "bg-good-soft text-good"
                                    : s.status === "missing" || s.status === "no_policy"
                                      ? "bg-surface-2 text-ink-2"
                                      : "bg-warn-soft text-warn"
                                }`}
                              >
                                {s.status.replaceAll("_", " ")}
                              </span>
                            </td>
                            <td className="text-xs text-ink-2">{s.cadence ?? "—"}</td>
                            <td className="tabular">{formatDate(s.latest_period_end)}</td>
                            <td className="num text-xs">
                              {s.period_age_days !== null ? `${s.period_age_days}d` : "—"}
                              {s.max_period_age_days !== null && <span className="text-ink-2"> / {s.max_period_age_days}d max</span>}
                            </td>
                            <td className="tabular">{formatDate(s.last_retrieved_at)}</td>
                            <td className="num text-xs">
                              {s.retrieval_age_days !== null ? `${s.retrieval_age_days}d` : "—"}
                              {s.max_retrieval_age_days !== null && <span className="text-ink-2"> / {s.max_retrieval_age_days}d max</span>}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <QualityNotice notes={env.notes} />
                </div>
              )}
            </Async>
          )}
        </div>
      </section>

      {/* Series-Level Data Quality Monitor (/api/v1/data/quality) */}
      <section className="panel overflow-hidden" aria-label="Series-level data quality monitor">
        <div className="panel-header">
          <div>
            <h2 id="quality" className="panel-title scroll-mt-28">Series Quality States &amp; Restricted Register (<code>/api/v1/data/quality</code>)</h2>
            {quality.data && (
              <p className="text-[11px] text-ink-2">
                {quality.data.data.series_total} series evaluated · <strong className="text-good">{quality.data.data.summary.ok} ok</strong> ·{" "}
                {quality.data.data.summary.unreliable} unreliable · {quality.data.data.summary.incomplete} incomplete ·{" "}
                {quality.data.data.summary.undated} undated · {quality.data.data.summary.unavailable} unavailable · {quality.data.data.summary.stale} stale
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <select
              aria-label="Filter quality state"
              className="control-input py-1"
              value={qualityStateFilter}
              onChange={(e) => setQualityStateFilter(e.target.value as QualityState | "")}
            >
              <option value="">All states</option>
              {(["ok", "unreliable", "incomplete", "undated", "unavailable", "stale"] as const).map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter quality geography"
              className="control-input py-1"
              value={qualityGeoFilter}
              onChange={(e) => setQualityGeoFilter(e.target.value)}
            >
              <option value="">All geographies</option>
              <option value="metro">Metro</option>
              <option value="county">County</option>
              <option value="state">State</option>
              <option value="nation">Nation</option>
            </select>
          </div>
        </div>
        <div className="p-3">
          {quality.error && (quality.error.status === 404 || quality.error.code === "http_error") ? (
            <Notice kind="info" title="Series quality endpoint pending backend merge">
              <code>GET /api/v1/data/quality</code> is documented in the third backend pass (`alex/integration-2026-12-06-v2`).
            </Notice>
          ) : (
            <Async state={quality}>
              {(env) => (
                <div className="space-y-3">
                  <div tabIndex={0} aria-label="Series quality states table" className="max-h-80 overflow-auto">
                    <table className="data">
                      <thead>
                        <tr>
                          <th scope="col">Series (Metric · Geo · Freq)</th>
                          <th scope="col">States</th>
                          <th scope="col">Release / Basis</th>
                          <th scope="col" className="num">Published / With Value</th>
                          <th scope="col" className="num">CV&gt;30% Share</th>
                          <th scope="col">Missing Reasons</th>
                        </tr>
                      </thead>
                      <tbody>
                        {env.data.series.slice(0, 120).map((s) => (
                          <tr key={`${s.metric_code}-${s.geo_type}-${s.category}-${s.product}`}>
                            <td>
                              <span className="font-medium">{metrics.name(s.metric_code)}</span>
                              <span className="block text-[10px] font-mono text-ink-2">
                                {s.geo_type} · {s.product} {s.category ? `· ${s.category}` : ""}
                              </span>
                            </td>
                            <td>
                              <div className="flex flex-wrap gap-1">
                                {s.states.map((st) => (
                                  <span
                                    key={st}
                                    className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                                      st === "ok"
                                        ? "bg-good-soft text-good"
                                        : st === "unreliable" || st === "stale"
                                          ? "bg-warn-soft text-warn"
                                          : "bg-surface-2 text-ink-2"
                                    }`}
                                  >
                                    {st}
                                  </span>
                                ))}
                                {s.by_design && (
                                  <span className="rounded border border-line bg-surface-2 px-1 py-0.5 text-[10px] text-ink-2">
                                    by design
                                  </span>
                                )}
                              </div>
                            </td>
                            <td className="text-[11px]">
                              <code>{s.release_id}</code>
                              <span className="block text-ink-2">{s.availability_basis ?? "unknown"}</span>
                            </td>
                            <td className="num tabular">
                              {s.with_value.toLocaleString()} / {s.published_rows.toLocaleString()}
                            </td>
                            <td className="num tabular">{s.unreliable_share !== null ? `${(s.unreliable_share * 100).toFixed(1)}%` : "—"}</td>
                            <td className="text-[10px] text-ink-2">
                              {Object.entries(s.missing_by_reason)
                                .map(([k, v]) => `${k}: ${v}`)
                                .join(", ") || "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {env.data.restricted.sources.length > 0 && (
                    <p className="text-[11px] text-ink-2">
                      <strong>Restricted sources:</strong>{" "}
                      {env.data.restricted.sources.map((r) => `${sourceName(r.source_id)} (${r.decision ?? "pending owner decision"})`).join("; ")}.
                    </p>
                  )}
                  <QualityNotice notes={env.notes} />
                </div>
              )}
            </Async>
          )}
        </div>
      </section>

      {/* Source Release Registry & Freshness */}
      <section className="panel overflow-hidden">
        <div className="panel-header">
          <h2 id="sources" className="panel-title scroll-mt-28">Source Releases &amp; Citations in {sid ? <code>{sid}</code> : "the snapshot"}</h2>
        </div>
        <Async state={rels}>
          {(d) => {
            const summaryRows = summarizeReleases(d.data);
            const q = releaseSearch.trim().toLowerCase();
            const individual = q
              ? d.data.filter((r) => r.release_id.toLowerCase().includes(q) || r.source_id.toLowerCase().includes(q))
              : d.data;
            return (
              <div className="space-y-3 p-3">
                <div className="overflow-x-auto">
                  <table className="data" data-testid="source-dates">
                    <thead>
                      <tr>
                        <th scope="col">Source</th>
                        <th scope="col" className="num">Releases</th>
                        <th scope="col">Latest publication</th>
                        <th scope="col">Latest available from</th>
                        <th scope="col">Freshness</th>
                        <th scope="col">Last retrieved</th>
                        <th scope="col" className="num">Unknown publication date</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summaryRows.map((s) => (
                        <tr key={s.source}>
                          <td className="font-medium">{sourceName(s.source)}</td>
                          <td className="num">{s.releases}</td>
                          <td className="tabular">{formatDate(s.latestPublished)}</td>
                          <td className="tabular">{formatDate(s.latestAvailable)}</td>
                          <td className="tabular text-xs text-ink-2">{daysSince(s.latestAvailable)}</td>
                          <td className="tabular">{formatDate(s.latestRetrieved)}</td>
                          <td className="num">{s.unknownDates}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <details className="rounded border border-line bg-surface-2 p-3">
                  <summary className="cursor-pointer text-xs font-semibold text-ink">
                    Full Release Registry, SHA-256 Hashes &amp; Licensing Links ({d.data.length} releases)
                  </summary>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                    <input
                      type="search"
                      placeholder="Filter release ID or source…"
                      aria-label="Filter release registry"
                      className="control-input w-64 py-1 text-xs"
                      value={releaseSearch}
                      onChange={(e) => setReleaseSearch(e.target.value)}
                    />
                    <button
                      type="button"
                      className="btn-terminal"
                      onClick={() => {
                        downloadCsv(
                          `releases-${d.snapshot_id}.csv`,
                          buildCsv(
                            ["source_id", "release_id", "published_at", "available_from", "availability_status", "retrieved_at", "sha256", "source_url", "terms_url"],
                            individual.map((r) => [r.source_id, r.release_id, r.published_at, r.available_from, r.availability_status, r.retrieved_at, r.sha256, r.source_url, r.terms_url]),
                            { snapshotId: d.snapshot_id, attribution: d.attribution },
                          ),
                        );
                      }}
                    >
                      Export Releases CSV
                    </button>
                  </div>
                  <div tabIndex={0} aria-label="Full release registry table" className="mt-2 max-h-80 overflow-auto">
                    <table className="data">
                      <thead>
                        <tr>
                          <th scope="col">Release ID</th>
                          <th scope="col">Source</th>
                          <th scope="col">Available from</th>
                          <th scope="col">Status</th>
                          <th scope="col">SHA-256</th>
                          <th scope="col">Citations &amp; Terms</th>
                        </tr>
                      </thead>
                      <tbody>
                        {individual.map((r) => (
                          <tr key={`${r.source_id}-${r.release_id}`}>
                            <td><code>{r.release_id}</code></td>
                            <td>{sourceName(r.source_id)}</td>
                            <td className="tabular">{formatDate(r.available_from)}</td>
                            <td className="text-xs">{r.availability_status.replaceAll("_", " ")}</td>
                            <td className="font-mono text-[11px] text-ink-2">{r.sha256.slice(0, 12)}…</td>
                            <td className="text-xs space-x-2">
                              <a href={r.source_url} target="_blank" rel="noreferrer" className="text-accent underline">
                                Source file
                              </a>
                              {r.terms_url && (
                                <a href={r.terms_url} target="_blank" rel="noreferrer" className="text-ink-2 underline">
                                  Terms
                                </a>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>

                <p className="text-xs text-ink-2">Releases with an unknown publication date are excluded from any “available as of” view.</p>
                <QualityNotice attribution={d.attribution} />
              </div>
            );
          }}
        </Async>
      </section>

      {/* Geographic Coverage */}
      <section className="panel overflow-hidden">
        <div className="panel-header">
          <h2 className="panel-title">Geographic Coverage &amp; Missing-Data Audit</h2>
        </div>
        <div className="p-3 space-y-3">
          <div className="flex flex-wrap gap-3">
            <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              Measure
              <select className="control-input max-w-[min(24rem,100%)]" value={covMetric} onChange={(e) => sel.update({ cov_metric: e.target.value })}>
                {metrics.list.filter((m) => m.observations > 0).map((m) => (
                  <option key={m.metric_code} value={m.metric_code}>{m.name}</option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              Geography
              <select className="control-input" value={covGeo} onChange={(e) => sel.update({ cov_geo: e.target.value })}>
                {(["nation", "state", "metro", "county", "school_district_unified", "school_district_elementary", "school_district_secondary"] as const).map((k) => (
                  <option key={k} value={k}>{GEO_TYPE_LABEL[k]}</option>
                ))}
              </select>
            </label>
          </div>
          <Async state={cov}>
            {(env) => (
              <>
                <div className="overflow-x-auto">
                  <table className="data">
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
                </div>
                <QualityNotice notes={env.notes} />
              </>
            )}
          </Async>
        </div>
      </section>

      {/* Searchable Metric Definitions Registry */}
      <section className="panel overflow-hidden">
        <div className="panel-header">
          <div>
            <h2 id="metrics" className="panel-title scroll-mt-28">Metric Definitions ({filteredMetrics.length} / {metrics.list.length})</h2>
            <p className="text-[11px] text-ink-2">All definitions are proposed until the owner approves them (decision 0001).</p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <input
              type="search"
              placeholder="Search metric or code…"
              aria-label="Search metric definitions"
              className="control-input py-1"
              value={metricSearch}
              onChange={(e) => setMetricSearch(e.target.value)}
            />
            <select aria-label="Filter by source" className="control-input py-1" value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
              <option value="">All sources</option>
              {metricSources.map((s) => (
                <option key={s} value={s}>{sourceName(s)}</option>
              ))}
            </select>
            <select aria-label="Filter by status" className="control-input py-1" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All statuses</option>
              {metricStatuses.map((s) => (
                <option key={s} value={s}>{s.replaceAll("_", " ")}</option>
              ))}
            </select>
          </div>
        </div>
        <div tabIndex={0} aria-label="Metric definitions table" className="overflow-x-auto max-h-[34rem]">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Measure</th>
                <th scope="col">Source</th>
                <th scope="col">Unit</th>
                <th scope="col">Universe</th>
                <th scope="col">Evidence class</th>
                <th scope="col">Status</th>
                <th scope="col">Caveat</th>
              </tr>
            </thead>
            <tbody>
              {filteredMetrics.map((m) => (
                <tr key={m.metric_code}>
                  <td>
                    <span className="font-medium text-ink">{m.name}</span>
                    <span className="block text-[11px] text-ink-2"><code>{m.metric_code}</code></span>
                  </td>
                  <td>{m.source ? sourceName(m.source) : "—"}</td>
                  <td>{m.unit ?? "—"}</td>
                  <td>{m.universe ?? "—"}</td>
                  <td>
                    <EvidenceBadge code={m.metric_code} />
                    {m.proxy_for && <span className="block text-[11px] text-ink-2">signal of {m.proxy_for}</span>}
                  </td>
                  <td>{m.status.replaceAll("_", " ")}</td>
                  <td className="text-xs text-ink-2">
                    {m.caveat ?? ""}
                    {m.not_a_measure_of && <span className="block">Not a measure of {m.not_a_measure_of}.</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Credential & Approval Readiness (Phase 18: never exposes credential values) */}
      <section className="panel overflow-hidden" aria-label="Credential and approval readiness">
        <div className="panel-header">
          <h2 id="licensing" className="panel-title scroll-mt-28">Acquisition Readiness &amp; Credential Impact (Secrets Never Exposed)</h2>
          <span className="text-xs text-ink-2">Backend reads keys strictly via environment variables</span>
        </div>
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Source</th>
                <th scope="col">Status / Tier</th>
                <th scope="col">Required Credential / Gate</th>
                <th scope="col">What It Unlocks</th>
                <th scope="col">Storage Footprint</th>
              </tr>
            </thead>
            <tbody>
              {NATIONWIDE_SOURCE_REGISTRY.filter((s) => s.accessClass !== "public_integrated").map((s) => (
                <tr key={s.sourceId}>
                  <td className="font-medium">{s.name}</td>
                  <td>
                    <span className="rounded border border-warn/40 bg-warn-soft px-1.5 py-0.5 text-[10px] font-semibold text-warn">
                      {s.accessClass.replaceAll("_", " ")}
                    </span>
                  </td>
                  <td className="font-mono text-xs">{s.credentialEnv ?? s.cost}</td>
                  <td className="text-xs text-ink-2">{s.credentialImpact}</td>
                  <td className="font-mono text-[11px] text-ink-2">{s.storageEstimate}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Methodology & Missing-Data Reference */}
      <section className="panel p-4 space-y-2 text-xs">
        <h2 id="methodology" className="panel-title scroll-mt-28">Methodology, Licensing &amp; Missing-Data Taxonomy</h2>
        <ul className="list-disc space-y-1.5 pl-5 text-ink-2">
          <li><strong className="text-ink">Missing-data semantics:</strong> Missing values are stored as <code>null</code> with an explicit reason (<code>not_published</code>, <code>suppressed_by_source</code>, <code>unaggregatable</code>, <code>incomplete_members</code>, <code>zero_denominator</code>), never coerced to zero.</li>
          <li><strong className="text-ink">ACS uncertainty:</strong> ACS estimates carry 90% margins of error. Reliability uses the coefficient of variation: ≤15% reliable, 15–30% use with caution, &gt;30% unreliable (proposed policy).</li>
          <li><strong className="text-ink">Statistical comparisons:</strong> Pairwise tests use one common release across all selected markets at 90% confidence, excluding overlapping territories.</li>
          <li><strong className="text-ink">Series continuity:</strong> Time series never splice different products, geography vintages, or Population Estimates vintages.</li>
          <li><strong className="text-ink">Point-in-time replay:</strong> The point-in-time cutoff date replays releases published by that date; releases with unknown publication dates are excluded.</li>
          <li><strong className="text-ink">Licensing &amp; gates:</strong> Public federal data (Census, IRS, FHFA, HMDA, BLS) and Freddie Mac PMMS (attributed, unaltered) are used; Realtor.com listing inventory remains gated until owner decision 18, and NCES school tables await P2 D1.</li>
        </ul>
      </section>
    </div>
  );
}
