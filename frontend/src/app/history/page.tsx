"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { defaultCategoryForMetric, flagText, formatDate, formatMoe, formatValue, FREQUENCY_OPTIONS_BY_METRIC, GEO_TYPE_LABEL, missingReasonText, productName, reliabilityOf, sourceName } from "@/lib/format";
import { geoKey, useSelection } from "@/lib/selection";
import { apiUrl, getJson, useApi } from "@/services/api";
import type { Envelope, GeographyDetail, Health, Observation, PriceRiskData, Profile, Release, Series } from "@/types/api";

const REPLAY_METRICS = [
  "acs_median_home_value",
  "acs_median_household_income",
  "acs_price_to_income",
  "acs_homeownership_rate",
  "acs_vacancy_rate",
  "pep_population",
  "pep_net_migration",
  "irs_net_migration_rate_filer",
  "irs_net_migration_individuals",
  "hmda_purchase_originations",
  "hmda_median_loan_amount",
  "bps_units_total",
  "qcew_employment",
  "qcew_avg_annual_pay",
  "bls_unemployment_rate",
  "fhfa_hpi_po_sa",
] as const;

const TRAJECTORY_OPTIONS = [
  { metric: "fhfa_hpi_po_sa", label: "FHFA HPI (Purchase-Only SA)" },
  { metric: "bps_units_total", label: "Permitted Units (BPS)" },
  { metric: "qcew_employment", label: "Covered Employment (QCEW)" },
  { metric: "pep_population", label: "Population (PEP)" },
  { metric: "acs_median_home_value", label: "Median Home Value (ACS)" },
  { metric: "irs_net_migration_rate_filer", label: "IRS Filer Net Migration Rate" },
] as const;

function pickObs(list: Observation[], code: string): Observation | undefined {
  return (
    list.find((o) => o.metric_code === code && o.category === "" && o.product === "acs1") ??
    list.find((o) => o.metric_code === code && o.category === "") ??
    list.find((o) => o.metric_code === code)
  );
}

export default function HistoricalIntelligencePage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const geo = sel.geo ?? { type: "metro" as const, id: "12420" };

  const [dateA, setDateA] = useState<string>("2024-07-01");
  const [dateB, setDateB] = useState<string>("2026-04-01");
  const [useLatestB, setUseLatestB] = useState<boolean>(true);
  const [profA, setProfA] = useState<Observation[] | null>(null);
  const [profB, setProfB] = useState<Observation[] | null>(null);
  const [loadingDiff, setLoadingDiff] = useState(false);

  const [trajMetric, setTrajMetric] = useState<string>("pep_population");
  const [trajCat, setTrajCat] = useState<string>("");
  const [relFilter, setRelFilter] = useState<string>("");
  const [shockPct, setShockPct] = useState<string>("-15");

  const health = useApi<Health>(apiUrl("/health"));
  const sid = sel.snapshot ?? health.data?.current_snapshot ?? null;
  const detail = useApi<Envelope<GeographyDetail>>(apiUrl(`/geographies/${geo.type}/${geo.id}`, { snapshot_id: sel.snapshot }));
  const releases = useApi<{ snapshot_id: string; data: Release[]; attribution: string[] }>(sid ? apiUrl(`/snapshots/${sid}/releases`) : null);
  const series = useApi<Envelope<Series>>(
    apiUrl(`/geographies/${geo.type}/${geo.id}/series`, { metric: trajMetric, category: trajCat, ...sel.apiParams }),
  );
  const riskEligible = geo.type === "nation" || geo.type === "state" || geo.type === "metro";
  const parsedShock = Number(shockPct);
  const riskShocks = Number.isFinite(parsedShock) && parsedShock >= -90 && parsedShock < 0 ? [-10, -20, parsedShock] : [-10, -20];
  const risk = useApi<Envelope<PriceRiskData>>(
    riskEligible ? apiUrl(`/geographies/${geo.type}/${geo.id}/risk`, { shock_pct: riskShocks, ...sel.apiParams }) : null,
  );

  useEffect(() => {
    const ctl = new AbortController();
    setLoadingDiff(true);
    Promise.all([
      getJson<Envelope<Profile>>(apiUrl(`/geographies/${geo.type}/${geo.id}/profile`, { snapshot_id: sel.snapshot, as_of: dateA || null }), ctl.signal),
      getJson<Envelope<Profile>>(
        apiUrl(`/geographies/${geo.type}/${geo.id}/profile`, { snapshot_id: sel.snapshot, as_of: useLatestB ? null : dateB || null }),
        ctl.signal,
      ),
    ]).then(
      ([a, b]) => {
        if (!ctl.signal.aborted) {
          setProfA(Object.values(a.data).flat());
          setProfB(Object.values(b.data).flat());
          setLoadingDiff(false);
        }
      },
      () => {
        if (!ctl.signal.aborted) setLoadingDiff(false);
      },
    );
    return () => ctl.abort();
  }, [geo.type, geo.id, sel.snapshot, dateA, dateB, useLatestB]);

  const geoName = detail.data?.data.vintages[0]?.name ?? geoKey(geo);
  const sortedReleases = useMemo(() => {
    if (!releases.data) return [];
    return [...releases.data.data]
      .filter((r) => !relFilter || r.source_id === relFilter)
      .sort((a, b) => (b.available_from ?? "").localeCompare(a.available_from ?? ""));
  }, [releases.data, relFilter]);

  const freqOpts = FREQUENCY_OPTIONS_BY_METRIC[trajMetric] ?? null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Historical Market Intelligence &amp; Point-in-Time Replay</h1>
          <p className="text-xs text-ink-2">
            Compare exact releases known at two historical dates, inspect revised vs initial vintage indicators, and audit release availability timelines.
          </p>
        </div>
        <GeoSearch snapshot={sel.snapshot} label="Select market" onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })} />
      </div>

      <Notice kind="warning" title="Point-in-time disclosure & revised data guardrails">
        <ul className="list-disc pl-4 space-y-0.5">
          <li><strong>Unknown publication dates are excluded:</strong> Selecting a historical cutoff date excludes releases whose <code>available_from</code> is null (such as current FHFA HPI files, which revise full history without per-vintage archival dates). Present-day revised data is never silently substituted for missing historical records.</li>
          <li><strong>Vintage revisions flagged:</strong> Multi-period datasets like Census PEP revise prior-year estimates annually (e.g. <code>vintage_2025</code> vs <code>vintage_2024</code>); quality flags display the exact vintage and revision behavior.</li>
        </ul>
      </Notice>

      {/* Dual-date historical replay controls */}
      <section className="panel p-4 space-y-3" aria-label="Historical date comparison">
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-3">
          <div>
            <h2 className="panel-title">Point-in-Time Diff: {geoName}</h2>
            <p className="text-[11px] text-ink-2">
              {GEO_TYPE_LABEL[geo.type]} · <code>{geo.id}</code> — inspect how available market facts changed between Date A and Date B.
            </p>
          </div>
          <div className="flex flex-wrap items-end gap-3 text-xs">
            <label className="flex flex-col gap-1 font-semibold uppercase tracking-wider text-ink-2 text-[10px]">
              Historical Date A (as of)
              <input
                type="date"
                className="control-input tabular"
                value={dateA}
                max={new Date().toISOString().slice(0, 10)}
                onChange={(e) => setDateA(e.target.value)}
              />
            </label>
            <div className="flex flex-col gap-1">
              <span className="font-semibold uppercase tracking-wider text-ink-2 text-[10px]">Comparison Date B</span>
              <div className="flex items-center gap-2">
                <input
                  type="date"
                  aria-label="Comparison Date B (as of)"
                  className="control-input tabular"
                  value={dateB}
                  disabled={useLatestB}
                  max={new Date().toISOString().slice(0, 10)}
                  onChange={(e) => setDateB(e.target.value)}
                />
                <label className="flex items-center gap-1 text-xs">
                  <input type="checkbox" checked={useLatestB} onChange={(e) => setUseLatestB(e.target.checked)} />
                  Latest snapshot
                </label>
              </div>
            </div>
            {profA && profB && (
              <button
                type="button"
                className="btn-terminal"
                onClick={() => {
                  const rows = REPLAY_METRICS.map((code) => {
                    const a = pickObs(profA, code);
                    const b = pickObs(profB, code);
                    return [
                      code,
                      metrics.name(code),
                      a?.value ?? null,
                      a?.period_label ?? "",
                      a?.release_id ?? "",
                      a?.available_from ?? "",
                      b?.value ?? null,
                      b?.period_label ?? "",
                      b?.release_id ?? "",
                      b?.available_from ?? "",
                    ];
                  });
                  const csv = buildCsv(
                    ["metric_code", "name", "val_a", "period_a", "release_a", "avail_a", "val_b", "period_b", "release_b", "avail_b"],
                    rows,
                    { snapshotId: sid, asOf: `${dateA} -> ${useLatestB ? "latest" : dateB}` },
                  );
                  downloadCsv(`historical-replay-${geo.type}-${geo.id}.csv`, csv);
                }}
              >
                Export Diff CSV
              </button>
            )}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="data" data-testid="historical-diff-table">
            <thead>
              <tr>
                <th scope="col">Indicator</th>
                <th scope="col" className="num">As of {dateA}</th>
                <th scope="col" className="num">{useLatestB ? "Latest in Snapshot" : `As of ${dateB}`}</th>
                <th scope="col" className="num">Change (B − A)</th>
                <th scope="col">Revision / Availability Disclosures</th>
              </tr>
            </thead>
            <tbody>
              {loadingDiff || !profA || !profB ? (
                <tr>
                  <td colSpan={5} className="text-center text-ink-2 py-4">
                    Loading point-in-time releases…
                  </td>
                </tr>
              ) : (
                REPLAY_METRICS.map((code) => {
                  const a = pickObs(profA, code);
                  const b = pickObs(profB, code);
                  const sameProd = a && b && a.product === b.product && a.unit === b.unit;
                  const diff = sameProd && a.value !== null && b.value !== null ? b.value - a.value : null;
                  const revisedFlags = [
                    ...(b?.quality_flags ?? []),
                    ...(a?.quality_flags ?? []),
                  ].filter((f, i, arr) => arr.indexOf(f) === i && (f.includes("revised") || f.includes("vintage") || f.includes("last_modified") || f.includes("retrieval")));
                  return (
                    <tr key={code}>
                      <th scope="row" className="!font-normal">
                        <span className="font-medium">{metrics.name(code)}</span>
                      </th>
                      <td className="num">
                        {a ? (
                          <div>
                            <span className="font-semibold tabular">{formatValue(a.value, a.unit)}</span>
                            <span className="block text-[10px] text-ink-2">
                              {a.value === null ? missingReasonText(a.missing_reason) : `${a.period_label} · ${productName(a.product)}`}
                            </span>
                            <span className="block text-[10px] text-ink-2">avail. {formatDate(a.available_from)}</span>
                          </div>
                        ) : (
                          <span className="text-na">Withheld / Unavailable</span>
                        )}
                      </td>
                      <td className="num">
                        {b ? (
                          <div>
                            <span className="font-semibold tabular">{formatValue(b.value, b.unit)}</span>
                            <span className="block text-[10px] text-ink-2">
                              {b.value === null ? missingReasonText(b.missing_reason) : `${b.period_label} · ${productName(b.product)}`}
                            </span>
                            <span className="block text-[10px] text-ink-2">avail. {formatDate(b.available_from)}</span>
                            {b.moe !== null && (
                              <span className="block text-[10px] text-ink-2 tabular">{formatMoe(b.moe, b.unit)}</span>
                            )}
                          </div>
                        ) : (
                          <span className="text-na">Withheld / Unavailable</span>
                        )}
                      </td>
                      <td className="num">
                        {diff !== null && b ? (
                          <div>
                            <span className={`font-semibold tabular ${diff > 0 ? "text-good" : diff < 0 ? "text-warn" : ""}`}>
                              {diff > 0 ? "+" : ""}{formatValue(diff, b.unit)}
                            </span>
                            {a?.period_end === b.period_end && a?.release_id !== b?.release_id && diff !== 0 && (
                              <span className="block text-[10px] text-warn">Revision of same period</span>
                            )}
                          </div>
                        ) : a && b && a.product !== b.product ? (
                          <span className="text-[10px] text-ink-2" title="ACS 1-year and ACS 5-year are not directly differenced">
                            Product changed ({productName(a.product)} → {productName(b.product)})
                          </span>
                        ) : (
                          <span className="text-ink-2">—</span>
                        )}
                      </td>
                      <td className="text-[11px] text-ink-2">
                        <div className="flex flex-wrap gap-1">
                          {b && <ReliabilityBadge grade={reliabilityOf(b.quality_flags, b.value, b.moe)} />}
                          {b && b.available_from === null && (
                            <span className="rounded border border-warn/40 bg-warn-soft px-1.5 py-0.5 text-[10px] text-warn">
                              Unverified pub date (excluded when as-of active)
                            </span>
                          )}
                          {revisedFlags.map((fl) => (
                            <span key={fl} className="rounded border border-line bg-surface-2 px-1.5 py-0.5 text-[10px]">
                              {flagText(fl) ?? fl.replaceAll("_", " ")}
                            </span>
                          ))}
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Historical Trajectory Respecting Global as_of */}
      <section className="panel p-4 space-y-3" aria-label="Historical indicator trajectory">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
          <div>
            <h2 className="panel-title">Historical Indicator Trajectory — {geoName}</h2>
            <p className="text-[11px] text-ink-2">
              Currently applying global cutoff: <code>{sel.asOf ?? "latest"}</code> · Multi-period releases show latest release only (never spliced).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="Trajectory indicator"
              className="control-input"
              value={trajMetric}
              onChange={(e) => {
                setTrajMetric(e.target.value);
                setTrajCat(defaultCategoryForMetric(e.target.value, null));
              }}
            >
              {TRAJECTORY_OPTIONS.map((o) => (
                <option key={o.metric} value={o.metric}>
                  {o.label}
                </option>
              ))}
            </select>
            {freqOpts && (
              <select aria-label="Trajectory frequency" className="control-input" value={trajCat} onChange={(e) => setTrajCat(e.target.value)}>
                {freqOpts.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>

        <Async
          state={series}
          empty={`No ${metrics.name(trajMetric)} trajectory available${sel.asOf ? ` as of ${sel.asOf} (FHFA HPI is excluded under strict as-of cutoffs because its publication dates are unverified)` : ""}.`}
        >
          {(env) => (
            <div className="space-y-2">
              <LineChart
                segments={env.data.segments}
                unit={env.data.segments[0]?.unit ?? ""}
                title={`${metrics.name(trajMetric)} historical series`}
              />
              <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} excludedUndated={env.excluded_undated_releases} />
            </div>
          )}
        </Async>
      </section>

      {/* Historical Geographic Price-Risk Drawdowns (/api/v1/geographies/{type}/{id}/risk) */}
      <section className="panel p-4 space-y-3" aria-label="Historical price drawdown risk">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
          <div>
            <h2 className="panel-title">Historical Price-Risk Drawdowns — {geoName}</h2>
            <p className="text-[11px] text-ink-2">
              FHFA quarterly index history (nation, state, metro only). Descriptive observed history — never a probability or price forecast.
            </p>
          </div>
          {riskEligible && (
            <label className="flex items-center gap-1.5 text-xs text-ink-2">
              Custom shock (%)
              <input
                type="number"
                min="-90"
                max="-1"
                step="1"
                className="control-input w-20 py-1 tabular"
                value={shockPct}
                onChange={(e) => setShockPct(e.target.value)}
              />
            </label>
          )}
        </div>
        {!riskEligible ? (
          <p className="text-xs text-ink-2">Historical quarterly drawdown risk is published for nation, states, and metros (not counties).</p>
        ) : risk.error && (risk.error.status === 404 || risk.error.code === "http_error") ? (
          <Notice kind="info" title="Historical drawdown risk unavailable in this view">
            {sel.asOf
              ? `Withheld for as_of=${sel.asOf}: the FHFA master file has no verified availability date.`
              : risk.error.message}
          </Notice>
        ) : (
          <Async state={risk}>
            {(env) => {
              const h = env.data.history;
              return (
                <div className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                    <div className="kpi-tile">
                      <p className="kpi-label">Deepest Peak-to-Trough</p>
                      <p className="kpi-value text-critical">{h.max_drawdown_pct.toFixed(1)}%</p>
                      <p className="text-[11px] text-ink-2">{h.peak_period} → {h.trough_period} ({h.decline_quarters}Q)</p>
                    </div>
                    <div className="kpi-tile">
                      <p className="kpi-label">Recovery Window</p>
                      <p className="kpi-value">{h.recovery_quarters !== null ? `${h.recovery_quarters}Q` : "Unrecovered"}</p>
                      <p className="text-[11px] text-ink-2">{h.recovered_period ? `Regained peak ${h.recovered_period}` : "Still below peak"}</p>
                    </div>
                    <div className="kpi-tile">
                      <p className="kpi-label">Distance from High</p>
                      <p className="kpi-value">{h.current_from_high_pct.toFixed(1)}%</p>
                      <p className="text-[11px] text-ink-2">Through {h.last_period} ({h.quarters} quarters)</p>
                    </div>
                    <div className="kpi-tile">
                      <p className="kpi-label">Worst 4Q Change / Vol</p>
                      <p className="kpi-value">{h.worst_four_quarter_change_pct !== null ? `${h.worst_four_quarter_change_pct.toFixed(1)}%` : "—"}</p>
                      <p className="text-[11px] text-ink-2">4Q change SD: {h.four_quarter_change_sd_pct?.toFixed(1) ?? "—"}%</p>
                    </div>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="data">
                      <thead>
                        <tr>
                          <th scope="col" className="num">Shock Scenario</th>
                          <th scope="col" className="num">Peer Markets Experiencing ≥ Decline</th>
                          <th scope="col" className="num">Peer Markets Compared</th>
                        </tr>
                      </thead>
                      <tbody>
                        {env.data.shock_context.map((sc) => (
                          <tr key={sc.shock_pct}>
                            <td className="num font-semibold">{sc.shock_pct}%</td>
                            <td className="num">
                              {sc.markets_with_a_decline_this_deep_pct !== null ? `${sc.markets_with_a_decline_this_deep_pct.toFixed(1)}%` : (sc.withheld ?? "Withheld (<10 peers)")}
                            </td>
                            <td className="num">{sc.markets}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                </div>
              );
            }}
          </Async>
        )}
      </section>

      {/* Source Release Availability Timeline */}
      <section className="panel overflow-hidden" aria-label="Release publication timeline">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Source Release Publication &amp; Availability Timeline</h2>
            <p className="text-[11px] text-ink-2">
              Chronological record of source releases, strict <code>available_from</code> dates (used for exact replay), and V13{" "}
              <code>first_available_from</code> release-calendar clocks (capped at verified availability; flagged <code>first_published_calendar</code> or{" "}
              <code>first_available_capped</code>).
            </p>
          </div>
          <select aria-label="Filter timeline by source" className="control-input text-xs" value={relFilter} onChange={(e) => setRelFilter(e.target.value)}>
            <option value="">All sources</option>
            {[...new Set((releases.data?.data ?? []).map((r) => r.source_id))].sort().map((s) => (
              <option key={s} value={s}>
                {sourceName(s)}
              </option>
            ))}
          </select>
        </div>
        <div tabIndex={0} aria-label="Source release timeline table" className="max-h-96 overflow-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Available From</th>
                <th scope="col">Source</th>
                <th scope="col">Release ID</th>
              <th scope="col">Retrieved At</th>
              <th scope="col">Official Published Date</th>
              <th scope="col">Availability Basis</th>
            </tr>
          </thead>
          <tbody>
            {sortedReleases.slice(0, 120).map((r) => (
              <tr key={`${r.source_id}-${r.release_id}`}>
                <td className="tabular font-medium">
                  {r.available_from ? formatDate(r.available_from) : <span className="text-warn">Unknown (excluded by as-of)</span>}
                </td>
                <td>{sourceName(r.source_id)}</td>
                <td><code>{r.release_id}</code></td>
                <td className="tabular">{formatDate(r.retrieved_at.slice(0, 10))}</td>
                <td className="tabular">{r.published_at ? formatDate(r.published_at) : "—"}</td>
                <td className="text-xs text-ink-2">{r.availability_status.replaceAll("_", " ")}</td>
              </tr>
            ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="flex flex-wrap gap-3 text-xs">
        <Link href={sel.href("/compare/", { geos: geoKey(geo) })} className="text-accent underline">
          Compare across markets →
        </Link>
        <Link href={sel.href("/data/")} className="text-accent underline">
          View Data Quality Command Center →
        </Link>
      </div>
    </div>
  );
}
