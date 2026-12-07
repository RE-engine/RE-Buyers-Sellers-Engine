"use client";

import Link from "next/link";
import { useState } from "react";
import { Async } from "@/components/Async";
import { GeoIndicesPanel } from "@/components/GeoIndicesPanel";
import { GeoSearch } from "@/components/GeoSearch";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatDate, sourceName } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, IndexCatalog, IndexName, IndexRankingData } from "@/types/api";

const INDEX_OPTIONS: { key: IndexName; label: string }[] = [
  { key: "buyer_demand", label: "Buyer demand index" },
  { key: "seller_pressure", label: "Seller pressure index" },
  { key: "market_liquidity", label: "Market liquidity score" },
  { key: "supply_demand_imbalance", label: "Supply-demand imbalance" },
  { key: "affordability", label: "Housing affordability" },
  { key: "migration_momentum", label: "Migration intelligence" },
  { key: "market_risk", label: "Market risk assessment" },
  { key: "opportunity", label: "Geographic opportunity ranking" },
];

export default function IndicesPage() {
  const sel = useSelection();
  const [filterText, setFilterText] = useState("");
  const index = (INDEX_OPTIONS.some((o) => o.key === sel.get("index")) ? sel.get("index") : "buyer_demand") as IndexName;
  const geoType = sel.get("idx_geo") === "county" ? "county" : "metro";
  const state = geoType === "county" && /^\d{2}$/.test(sel.get("state") ?? "") ? sel.get("state") : null;
  const defaultMinPop = geoType === "county" ? "10000" : "0";
  const minPop = Number(sel.get("min_pop") ?? defaultMinPop) || 0;
  const order = sel.get("order") === "asc" ? "asc" : "desc";
  const page = Math.max(0, Number(sel.get("page") ?? 0) || 0);
  const PAGE_SIZE = 50;

  const catalog = useApi<IndexCatalog>(apiUrl("/indices"));
  const ranking = useApi<Envelope<IndexRankingData>>(
    catalog.data
      ? apiUrl(`/indices/${index}`, {
          geo_type: geoType,
          state,
          min_population: minPop,
          order,
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
          ...sel.apiParams,
        })
      : null,
  );

  const backendUnavailable = catalog.error && (catalog.error.status === 404 || catalog.error.code === "http_error");

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Experimental Market Indices &amp; Screening</h1>
          <p className="text-xs text-ink-2">
            Transparent, equal-weighted percentile composites of public indicators across metros and counties.
          </p>
        </div>
        <span className="rounded border border-warn/50 bg-warn-soft px-2 py-0.5 text-xs font-semibold text-warn">
          Experimental · Descriptive Only (Owner Decision 13)
        </span>
      </div>

      <Notice kind="experimental" title="Descriptive relative ranks, not price forecasts">
        Each index averages percentile ranks (0–100) across geographies of one type using equal weights. Out-of-sample validation (2015–2025) found
        that <strong>none of these indices beats trailing price momentum at 9-month house-price prediction</strong>. Use them to inspect relative
        market conditions and their underlying components; use <Link className="text-accent underline" href={sel.href("/forecasts/")}>Forecasts</Link> for
        backtested short-horizon predictions.
      </Notice>

      {backendUnavailable ? (
        <Notice kind="info" title="Market Indices endpoint pending backend merge">
          <p>
            <code>GET /api/v1/indices</code> is not active on the running backend server yet. This route is implemented on{" "}
            <code>alex/backend-intelligence</code> and becomes live once merged and rebuilt at <code>TRANSFORM_VERSION=3</code>.
          </p>
          <p className="mt-1 text-ink-2">
            Until then, use <Link className="text-accent underline" href={sel.href("/rankings/")}>Rankings</Link> and{" "}
            <Link className="text-accent underline" href={sel.href("/compare/")}>Compare</Link> for verified single-metric indicators.
          </p>
        </Notice>
      ) : (
        <Async state={catalog}>
          {(cat) => {
            const activeDef = cat.data.find((d) => d.index === index);
            return (
              <div className="space-y-5">
                {/* Controls */}
                <form className="panel flex flex-wrap items-end gap-3 p-3 text-xs" onSubmit={(e) => e.preventDefault()}>
                  <label className="flex flex-col gap-1 min-w-0 max-w-full">
                    <span className="font-semibold uppercase tracking-wider text-ink-2">Index</span>
                    <select
                      className="control-input max-w-[min(20rem,calc(100vw-3rem))] min-w-0"
                      value={index}
                      onChange={(e) => sel.update({ index: e.target.value, page: null })}
                    >
                      {INDEX_OPTIONS.map((o) => (
                        <option key={o.key} value={o.key}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col gap-1 min-w-0 max-w-full">
                    <span className="font-semibold uppercase tracking-wider text-ink-2">Geography</span>
                    <select
                      className="control-input max-w-[min(20rem,calc(100vw-3rem))] min-w-0"
                      value={geoType}
                      onChange={(e) => sel.update({ idx_geo: e.target.value, state: null, min_pop: null, page: null })}
                    >
                      <option value="metro">Metro areas (CBSA 2023)</option>
                      <option value="county">Counties</option>
                    </select>
                  </label>
                  {geoType === "county" && (
                    <label className="flex flex-col gap-1 min-w-0">
                      <span className="font-semibold uppercase tracking-wider text-ink-2">State FIPS</span>
                      <input
                        className="control-input w-20 font-mono"
                        maxLength={2}
                        placeholder="e.g. 48"
                        defaultValue={state ?? ""}
                        onBlur={(e) => sel.update({ state: /^\d{2}$/.test(e.target.value) ? e.target.value : null, page: null })}
                      />
                    </label>
                  )}
                  <label className="flex flex-col gap-1 min-w-0 max-w-full">
                    <span className="font-semibold uppercase tracking-wider text-ink-2">Min population</span>
                    <select
                      className="control-input max-w-[min(20rem,calc(100vw-3rem))] min-w-0"
                      value={String(minPop)}
                      onChange={(e) => sel.update({ min_pop: e.target.value, page: null })}
                    >
                      <option value="0">All populations (include noisy small areas)</option>
                      <option value="10000">10,000+ residents (recommended)</option>
                      <option value="50000">50,000+ residents</option>
                      <option value="100000">100,000+ residents</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="font-semibold uppercase tracking-wider text-ink-2">Order</span>
                    <select className="control-input" value={order} onChange={(e) => sel.update({ order: e.target.value, page: null })}>
                      <option value="desc">Highest score first</option>
                      <option value="asc">Lowest score first</option>
                    </select>
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="font-semibold uppercase tracking-wider text-ink-2">Filter page</span>
                    <input
                      type="search"
                      className="control-input w-44"
                      placeholder="Name or GEOID…"
                      value={filterText}
                      onChange={(e) => setFilterText(e.target.value)}
                    />
                  </label>
                  {ranking.data && (
                    <button
                      type="button"
                      className="btn-terminal"
                      onClick={() => {
                        const env = ranking.data!;
                        const csv = buildCsv(
                          ["rank", "of", "geo_id", "name", "score", "sensitivity_low", "sensitivity_high", "component_spread", "components_used", "population", "flags"],
                          env.data.rows.map((r) => [
                            r.rank,
                            r.of,
                            r.geo_id,
                            r.name,
                            r.score.toFixed(2),
                            r.sensitivity_range?.[0] ?? "",
                            r.sensitivity_range?.[1] ?? "",
                            r.component_spread ?? "",
                            r.components_used,
                            r.population,
                            r.flags.join(";"),
                          ]),
                          {
                            snapshotId: env.snapshot_id,
                            asOf: env.available_as_of,
                            disclaimer: "Experimental descriptive percentile index; not a forecast or investment recommendation",
                            attribution: env.attribution,
                          },
                        );
                        downloadCsv(`index-${index}-${geoType}-p${page + 1}.csv`, csv);
                      }}
                    >
                      Export Index CSV
                    </button>
                  )}
                </form>

                {activeDef && (
                  <section className="panel p-3 text-xs space-y-2" aria-label="Index definition">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-semibold text-ink">{activeDef.question}</p>
                        {activeDef.kind && (
                          <span className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] text-ink-2">
                            {activeDef.kind.replaceAll("_", " ")}
                          </span>
                        )}
                      </div>
                      <span className="text-ink-2">
                        Index v{cat.version} · ACS max CV {cat.acs_max_cv_pct}% · min {Math.round(cat.minimum_component_share * 100)}% components
                        {activeDef.methodology && <> · <code>{activeDef.methodology}</code></>}
                      </span>
                    </div>
                    {activeDef.components && (
                      <div className="flex flex-wrap gap-1.5">
                        {activeDef.components.map((c) => (
                          <span key={c.component} className="rounded border border-line bg-surface-2 px-2 py-0.5" title={c.definition}>
                            <span className="font-mono text-accent">{c.direction > 0 ? "+" : "−"}</span> {c.label}
                          </span>
                        ))}
                      </div>
                    )}
                    {activeDef.combines && (
                      <div className="flex flex-wrap gap-1.5">
                        {activeDef.combines.map((p) => (
                          <span key={p.index} className="rounded border border-line bg-surface-2 px-2 py-0.5">
                            <span className="font-mono text-accent">{p.direction > 0 ? "+" : "−"}</span> {p.index.replaceAll("_", " ")}
                          </span>
                        ))}
                      </div>
                    )}
                    {activeDef.validation && (
                      <div className="rounded border border-line bg-surface-2 px-2.5 py-1.5 text-[11px] text-ink-2">
                        <strong className="text-ink">9-month Spearman validation: </strong>
                        {activeDef.validation.status === "experimental_evidence" && activeDef.validation.spearman ? (
                          <span className="tabular">
                            mean {activeDef.validation.spearman.mean.toFixed(3)} (95% CI{" "}
                            {activeDef.validation.spearman.ci95[0].toFixed(3)} to {activeDef.validation.spearman.ci95[1].toFixed(3)},{" "}
                            {activeDef.validation.spearman.n_origins} origins)
                            {activeDef.validation.baseline_momentum && (
                              <> · naive 4Q momentum {activeDef.validation.baseline_momentum.mean.toFixed(3)}</>
                            )}
                            {activeDef.validation.difference_from_momentum && (
                              <> · diff vs momentum {activeDef.validation.difference_from_momentum.mean.toFixed(3)}</>
                            )}
                          </span>
                        ) : (
                          <span>{activeDef.validation.reason ?? activeDef.validation.status.replaceAll("_", " ")}</span>
                        )}
                      </div>
                    )}
                    {activeDef.limitations && activeDef.limitations.length > 0 && (
                      <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-ink-2">
                        {activeDef.limitations.map((lim) => (
                          <li key={lim}>{lim}</li>
                        ))}
                      </ul>
                    )}
                  </section>
                )}

                <Async state={ranking} empty="No geographies scored for this index and as-of date.">
                  {(env) => {
                    const d = env.data;
                    const q = filterText.trim().toLowerCase();
                    const rows = q
                      ? d.rows.filter((r) => (r.name ?? "").toLowerCase().includes(q) || r.geo_id.toLowerCase().includes(q))
                      : d.rows;
                    const unavailableEntries = Object.entries(d.unavailable_components ?? {});
                    const total = env.page?.total ?? d.rows.length;

                    return (
                      <div className="space-y-4">
                        {unavailableEntries.length > 0 && (
                          <Notice kind="info" title="Excluded / unavailable components in this run">
                            <ul className="list-disc pl-4 space-y-0.5">
                              {unavailableEntries.map(([comp, reason]) => (
                                <li key={comp}>
                                  <code>{comp}</code>: {reason}
                                </li>
                              ))}
                            </ul>
                          </Notice>
                        )}

                        <div className="panel overflow-hidden">
                          <div className="panel-header">
                            <span className="panel-title">
                              {d.index.label} ({d.scored.toLocaleString()} scored {geoType === "metro" ? "metros" : "counties"})
                            </span>
                            <span className="text-xs text-ink-2 tabular">
                              Showing {rows.length} rows (filtered total: {total.toLocaleString()})
                              {d.coverage && (
                                <>
                                  {" "}· coverage {d.coverage.scored}/{d.coverage.geographies_with_inputs} (
                                  {(d.coverage.scored_share * 100).toFixed(0)}%)
                                  {d.coverage.latest_component_available_from && ` · latest avail. ${formatDate(d.coverage.latest_component_available_from)}`}
                                </>
                              )}
                            </span>
                          </div>
                          <div className="overflow-x-auto">
                            <table className="data">
                              <thead>
                                <tr>
                                  <th scope="col" className="num">Rank</th>
                                  <th scope="col">Geography</th>
                                  <th scope="col" className="num">Score (0–100)</th>
                                  <th scope="col" className="num">Sensitivity range</th>
                                  <th scope="col" className="num">Spread</th>
                                  <th scope="col" className="num">Components</th>
                                  <th scope="col" className="num">Population</th>
                                  <th scope="col">Flags</th>
                                </tr>
                              </thead>
                              <tbody>
                                {rows.map((r) => (
                                  <tr key={r.geo_id}>
                                    <td className="num font-mono">{r.rank}</td>
                                    <td>
                                      <Link className="font-medium text-accent underline" href={sel.href("/explore/", { geo: `${geoType}:${r.geo_id}` })}>
                                        {r.name ?? r.geo_id}
                                      </Link>
                                      <span className="ml-1.5 font-mono text-[11px] text-ink-2">{r.geo_id}</span>
                                    </td>
                                    <td className="num font-semibold">{r.score.toFixed(1)}</td>
                                    <td className="num text-ink-2">
                                      {r.sensitivity_range ? `${r.sensitivity_range[0].toFixed(1)}–${r.sensitivity_range[1].toFixed(1)}` : "—"}
                                    </td>
                                    <td className="num">{r.component_spread !== null ? r.component_spread.toFixed(1) : "—"}</td>
                                    <td className="num">{r.components_used}</td>
                                    <td className="num">{r.population !== null ? r.population.toLocaleString() : "—"}</td>
                                    <td>
                                      {r.flags.includes("small_population") ? (
                                        <span className="rounded border border-warn/50 bg-warn-soft px-1.5 py-0.5 text-[10px] text-warn">
                                          small pop (&lt;10k)
                                        </span>
                                      ) : (
                                        <span className="text-xs text-ink-2">—</span>
                                      )}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>

                        <nav aria-label="Index pages" className="flex items-center gap-3 text-xs">
                          <button type="button" className="btn-terminal" disabled={page === 0} onClick={() => sel.update({ page: String(page - 1) })}>
                            Previous
                          </button>
                          <span className="tabular text-ink-2">
                            Page {page + 1} of {Math.max(1, Math.ceil(total / PAGE_SIZE))}
                          </span>
                          <button
                            type="button"
                            className="btn-terminal"
                            disabled={(page + 1) * PAGE_SIZE >= total}
                            onClick={() => sel.update({ page: String(page + 1) })}
                          >
                            Next
                          </button>
                        </nav>

                        {d.components.length > 0 && (
                          <details className="panel p-3 text-xs">
                            <summary className="cursor-pointer font-semibold text-ink">
                              Component Releases &amp; Provenance ({d.components.length} active inputs)
                            </summary>
                            <div className="mt-2 overflow-x-auto">
                              <table className="data">
                                <thead>
                                  <tr>
                                    <th scope="col">Component</th>
                                    <th scope="col">Period</th>
                                    <th scope="col">Releases</th>
                                    <th scope="col">Sources</th>
                                    <th scope="col">Available from</th>
                                    <th scope="col" className="num">CV&gt;30% excluded</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {d.components.map((c) => (
                                    <tr key={c.component}>
                                      <td className="font-medium">{c.label}</td>
                                      <td>{c.period}</td>
                                      <td><code>{c.releases.join(", ")}</code></td>
                                      <td>{c.sources.map(sourceName).join(", ")}</td>
                                      <td className="tabular">{formatDate(c.available_from)}</td>
                                      <td className="num">{c.excluded_unreliable}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          </details>
                        )}

                        <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                      </div>
                    );
                  }}
                </Async>

                {/* Inspect a specific geography across all 8 indices */}
                <section className="panel p-4 space-y-3" aria-label="Single-market index breakdown">
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <GeoSearch
                      snapshot={sel.snapshot}
                      label="Inspect all 8 experimental indices for a county or metro"
                      geoTypes={["metro", "county"]}
                      onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })}
                    />
                  </div>
                  {sel.geo && <GeoIndicesPanel geo={sel.geo} />}
                </section>
              </div>
            );
          }}
        </Async>
      )}
    </div>
  );
}
