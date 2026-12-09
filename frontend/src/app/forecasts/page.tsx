"use client";

import Link from "next/link";
import { useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { ForecastEvaluationPanel } from "@/components/StatCharts";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatDate, formatGrowth, formatValue, GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection, type GeoRef } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, FeatureBacktestData, FeaturePanelData, ForecastRecord, ForecastTarget, GeoType, Series } from "@/types/api";

const STATUS_LABEL: Record<string, string> = {
  passes_backtest_pending_approval: "Passed backtest · pending approval",
  passes_retrospective_backtest_pending_approval: "Passed retrospective backtest · pending approval",
  poor_calibration: "Beats baseline · intervals unreliable",
  skill_not_significant: "Gain over baseline not significant",
  baseline_only: "No skill over naive baseline",
  insufficient_test_origins: "Too little test evidence",
  insufficient_history: "No test evidence",
};
const STATUS_CLS: Record<string, string> = {
  passes_backtest_pending_approval: "text-good",
  passes_retrospective_backtest_pending_approval: "text-good",
  poor_calibration: "text-warn",
  skill_not_significant: "text-warn",
  baseline_only: "text-ink-2",
  insufficient_test_origins: "text-ink-2",
  insufficient_history: "text-ink-2",
};

const pval = (p: number | null | undefined) => (p === null || p === undefined ? "—" : p < 0.001 ? "< 0.001" : p.toFixed(3));
const CATEGORY: Record<string, string> = { fhfa_hpi_po_sa: "quarterly", fhfa_hpi_at_nsa: "quarterly" };
const FORECAST_GEOS: GeoType[] = ["nation", "state", "metro", "county"];
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(1)}%`);
const plural = (n: number, unit: string) => `${n} ${unit}${n > 1 ? "s" : ""}`;

const QUICK_FORECAST_MARKETS = [
  ["metro:12420", "Austin metro"],
  ["county:48453", "Travis County, TX"],
  ["state:48", "Texas"],
  ["nation:1", "United States"],
] as const;

export default function ForecastsPage() {
  const sel = useSelection();
  const [targetFilter, setTargetFilter] = useState("");
  const targets = useApi<Envelope<ForecastTarget[]>>(apiUrl("/forecasts/targets", sel.apiParams));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Short-Horizon Forecasting &amp; Validation</h1>
          <p className="text-xs text-ink-2">
            Walk-forward backtested statistical extrapolations strictly constrained to &lt; 12 months for residential property-value change.
          </p>
        </div>
        <span className="rounded border border-warn/50 bg-warn-soft px-2 py-0.5 text-xs font-semibold text-warn">
          Experimental · Unapproved
        </span>
      </div>

      <Notice kind="experimental" title="Not approved for decisions">
        These are statistical extrapolations checked by walk-forward backtests. No target has owner approval. Property-value horizons stop at
        under 12 months (monthly horizons 1–9 and quarterly horizons 1–3). Intervals are 80% ranges from past out-of-sample errors and can miss sudden market changes.
        <strong> ZIP/ZCTA, Census tract, and property-level forecasts are unsupported and never fabricated.</strong> This is not an appraisal or a price guarantee.
      </Notice>
      <p className="text-sm text-ink-2">Household growth forecasts need a longer run of comparable annual Census estimates.</p>

      <section className="panel p-3" aria-label="Evidence classification">
        <h2 id="model-documentation" className="panel-title mb-2 scroll-mt-28">How this platform separates evidence tiers</h2>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          <div className="rounded border border-line bg-surface-2 p-2">
            <span className="font-semibold text-ink">1. Observed History</span>
            <p className="mt-0.5 text-ink-2">Published Census, IRS, FHFA, HMDA, BLS, BPS, and PMMS measurements with source releases and MOEs.</p>
          </div>
          <div className="rounded border border-line bg-surface-2 p-2">
            <span className="font-semibold text-accent">2. Descriptive Indices</span>
            <p className="mt-0.5 text-ink-2">
              Equal-weighted percentile composites (<Link className="text-accent underline" href={sel.href("/indices/")}>Market Indices</Link>) that rank markets today; not price forecasts.
            </p>
          </div>
          <div className="rounded border border-line bg-surface-2 p-2">
            <span className="font-semibold text-good">3. Validated Backtests</span>
            <p className="mt-0.5 text-ink-2">Walk-forward out-of-sample tests comparing MAE, RMSE, MASE, and Diebold-Mariano p-values against naive baselines.</p>
          </div>
          <div className="rounded border border-line bg-surface-2 p-2">
            <span className="font-semibold text-warn">4. Experimental Forecasts</span>
            <p className="mt-0.5 text-ink-2">Prospective sub-12m property-value and 1–5y population projections awaiting owner sign-off; missing cells show null reasons.</p>
          </div>
        </div>
      </section>

      {sel.asOf && (
        <Notice kind="info">Forecasts are fitted on the whole snapshot, so they are withheld for dates before the newest data they use.</Notice>
      )}

      <Async state={targets}>
        {(env) => {
          const allTargets = env.data;
          const uniqueTargetNames = [...new Set(allTargets.map((t) => t.target))];
          const rows = targetFilter ? allTargets.filter((t) => t.target === targetFilter) : allTargets;
          return (
            <section className="panel overflow-hidden">
              <div className="panel-header">
                <h2 id="backtesting" className="panel-title scroll-mt-28">Published model by target and horizon, with out-of-sample test results</h2>
                <label className="flex items-center gap-1.5 text-xs text-ink-2">
                  Target
                  <select className="control-input py-1" value={targetFilter} onChange={(e) => setTargetFilter(e.target.value)}>
                    <option value="">All targets</option>
                    {uniqueTargetNames.map((t) => (
                      <option key={t} value={t}>
                        {t.replaceAll("_", " ")}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="overflow-x-auto">
                <table className="data" data-testid="forecast-targets">
                  <thead>
                    <tr>
                      <th scope="col">Target</th>
                      <th scope="col" className="num">Horizon</th>
                      <th scope="col">Model</th>
                      <th scope="col">Validation status</th>
                      <th scope="col" className="num">Test MAE</th>
                      <th scope="col" className="num">Test RMSE</th>
                      <th scope="col" className="num">MASE</th>
                      <th scope="col" className="num">Skill vs naive</th>
                      <th scope="col" className="num">
                        <abbr title="One-sided Diebold-Mariano test across forecast origins that the model beats the naive baseline">p-value</abbr>
                      </th>
                      <th scope="col" className="num">80% interval coverage</th>
                      <th scope="col" className="num">Test origins</th>
                      <th scope="col" className="num">Geographies</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((t) => (
                      <tr key={`${t.target}-${t.horizon}`}>
                        <td>
                          <span>{t.target.replaceAll("_", " ")}</span>
                          {(t.horizon_unit === "quarter" || t.horizon_unit === "month") ? (
                            <span className="ml-1.5 rounded border border-accent/40 bg-accent-soft px-1 py-0.5 font-mono text-[10px] text-accent">
                              &lt;12m
                            </span>
                          ) : (
                            <span className="ml-1.5 rounded border border-warn/50 bg-warn-soft px-1 py-0.5 font-mono text-[10px] text-warn">
                              &ge;12m legacy
                            </span>
                          )}
                        </td>
                        <td className="num">{plural(t.horizon, t.horizon_unit)}</td>
                        <td className="font-mono text-xs">{t.model}</td>
                        <td title={t.status_meaning ?? undefined} className={STATUS_CLS[t.validation_status] ?? "text-ink-2"}>
                          {STATUS_LABEL[t.validation_status] ?? t.validation_status}
                        </td>
                        <td className="num">{pct(t.test_mae)}</td>
                        <td className="num">{pct(t.test_rmse)}</td>
                        <td className="num">{t.test_mase !== null ? t.test_mase.toFixed(2) : "—"}</td>
                        <td className="num">{t.test_skill_vs_naive === null ? "—" : `${(t.test_skill_vs_naive * 100).toFixed(0)}%`}</td>
                        <td className="num">{pval(t.test_dm_pvalue_vs_naive)}</td>
                        <td className="num">
                          {pct(t.test_interval_coverage)}
                          {t.test_interval_coverage !== null && t.test_interval_coverage_se != null && (
                            <span className="text-ink-2"> ± {(t.test_interval_coverage_se * 100).toFixed(1)}</span>
                          )}
                        </td>
                        <td className="num">{t.test_origins ?? "—"}</td>
                        <td className="num">{t.geographies.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="border-t border-line px-3 py-2 text-xs text-ink-2">
                MAE &amp; RMSE are in growth points. MASE &lt; 1.0 indicates improvement over naive. Skill vs naive = 1 − MAE / naive MAE. Coverage target is 80%; ± is one clustered SE by forecast origin.
              </div>
              <div className="px-3 pb-3">
                <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            </section>
          );
        }}
      </Async>

      <Prospective />

      <FeaturePanelResearch geo={sel.geo} />

      <ForecastEvaluationPanel />

      <section className="space-y-3">
        <div className="panel p-3 flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-wrap items-end gap-3">
            <GeoSearch
              snapshot={sel.snapshot}
              label="Forecasts for a market"
              geoTypes={FORECAST_GEOS}
              onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })}
            />
            {sel.geo && (
              <p className="pb-1 text-xs text-ink-2">
                Showing {GEO_TYPE_LABEL[sel.geo.type].toLowerCase()} <code className="text-ink">{sel.geo.id}</code>
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-ink-2">Quick select:</span>
            {QUICK_FORECAST_MARKETS.map(([g, lbl]) => (
              <button
                key={g}
                type="button"
                className="btn-terminal py-1"
                onClick={() => sel.update({ geo: g })}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
        {sel.geo && <GeoForecasts geo={sel.geo} key={`${sel.geo.type}:${sel.geo.id}`} />}
      </section>
    </div>
  );
}

function GeoForecasts({ geo }: { geo: GeoRef }) {
  const sel = useSelection();
  const f = useApi<Envelope<ForecastRecord[]>>(apiUrl(`/geographies/${geo.type}/${geo.id}/forecasts`, sel.apiParams));
  return (
    <Async state={f} empty="No forecasts for this geography (too little history, or not a forecast geography).">
      {(env) => {
        const targets = [...new Set(env.data.map((r) => r.target))];
        return (
          <div className="space-y-4">
            <div className="flex justify-end">
              <button
                type="button"
                className="btn-terminal"
                onClick={() => {
                  const csv = buildCsv(
                    ["target", "metric", "horizon", "horizon_unit", "target_period", "months_ahead", "point_growth", "lower_80", "upper_80", "point_level", "model", "validation_status"],
                    env.data.map((r) => [
                      r.target,
                      r.metric_code,
                      r.horizon,
                      r.horizon_unit,
                      r.target_period,
                      r.months_ahead,
                      r.point,
                      r.lower,
                      r.upper,
                      r.point_level,
                      r.model,
                      r.validation_status,
                    ]),
                    { snapshotId: env.snapshot_id, asOf: env.available_as_of, disclaimer: "experimental_not_approved_for_decisions", attribution: env.attribution },
                  );
                  downloadCsv(`forecasts-${geo.type}-${geo.id}.csv`, csv);
                }}
              >
                Export Forecasts CSV (Experimental)
              </button>
            </div>
            {targets.map((t) => (
              <TargetForecast key={t} geo={geo} target={t} recs={env.data.filter((r) => r.target === t)} />
            ))}
            <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
          </div>
        );
      }}
    </Async>
  );
}

function TargetForecast({ geo, target, recs }: { geo: GeoRef; target: string; recs: ForecastRecord[] }) {
  const sel = useSelection();
  const metrics = useMetrics();
  const metric = recs[0].metric_code;
  const unit = metrics.byCode[metric]?.unit ?? "";
  const histCategory = target === "property_value_change_monthly" ? "monthly" : (CATEGORY[metric] ?? "");
  const hist = useApi<Envelope<Series>>(
    apiUrl(`/geographies/${geo.type}/${geo.id}/series`, { metric, category: histCategory, ...sel.apiParams }),
  );
  const sorted = [...recs].sort((a, b) => a.horizon - b.horizon);
  const points = sorted.map((r) => ({
    date: r.target_period.slice(0, 10),
    label: r.target_period.slice(0, 10),
    point: r.point_level,
    lower: r.lower_level,
    upper: r.upper_level,
  }));
  const since = new Date(recs[0].origin_period);
  since.setUTCFullYear(since.getUTCFullYear() - 10);
  const segments = hist.data
    ? hist.data.data.segments.slice(-1).map((sg) => ({ ...sg, points: sg.points.filter((p) => new Date(p.period_end) >= since) }))
    : [];
  const oneModel = new Set(sorted.map((r) => r.model)).size === 1;
  return (
    <article className="panel p-4 space-y-3" aria-label={`${target} forecast`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
        <div>
          <h3 className="text-sm font-semibold">
            {target.replaceAll("_", " ")} · {metrics.name(metric)}
          </h3>
          <p className="text-xs text-ink-2">
            Origin {formatDate(recs[0].origin_period)} (data available {formatDate(recs[0].origin_date)}) · origin level{" "}
            {formatValue(recs[0].origin_level, unit)} · training snapshot <code>{recs[0].training_snapshot}</code>
          </p>
        </div>
        <span className="rounded border border-warn/50 bg-warn-soft px-1.5 py-0.5 text-[11px] font-medium text-warn">
          Experimental · 80% interval
        </span>
      </div>
      {segments.length > 0 && (
        <div>
          <LineChart segments={segments} unit={unit} title={`${metrics.name(metric)}: history and forecast`} forecast={points} connected={oneModel} />
        </div>
      )}
      <div className="overflow-x-auto">
        <table className="data" data-testid="forecast-table">
          <thead>
            <tr>
              <th scope="col">Horizon</th>
              <th scope="col">Target period</th>
              <th scope="col" className="num">Months after data release</th>
              <th scope="col" className="num">Point (growth)</th>
              <th scope="col" className="num">80% interval</th>
              <th scope="col" className="num">Level</th>
              <th scope="col">Model</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={`${r.horizon}-${r.model}`}>
                <td>{plural(r.horizon, r.horizon_unit)}</td>
                <td>{formatDate(r.target_period)}</td>
                <td className="num">{r.months_ahead.toFixed(1)}</td>
                <td className="num font-semibold">{formatGrowth(r.point)}</td>
                <td className="num">
                  {formatGrowth(r.lower)} to {formatGrowth(r.upper)}
                </td>
                <td className="num">{formatValue(r.point_level, unit)}</td>
                <td className="font-mono text-xs">{r.model}</td>
                <td title={r.status_meaning ?? undefined} className={STATUS_CLS[r.validation_status] ?? "text-ink-2"}>
                  {STATUS_LABEL[r.validation_status] ?? r.validation_status}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}

type ProspectiveRow = {
  horizon: number;
  matured: number;
  matured_origins?: number;
  interval_coverage: number | null;
  skill_vs_naive: number | null;
  dm_pvalue_vs_naive?: number | null;
  pending?: number;
  next_target_period?: string | null;
};
type ProspectiveData = {
  targets: Record<string, ProspectiveRow[]>;
  ledger_files: number;
  first_snapshot: string | null;
  integrity_problems?: { file: string; problem: string }[];
};

function FeaturePanelResearch({ geo }: { geo: GeoRef | null }) {
  const sel = useSelection();
  const countyId = geo?.type === "county" ? geo.id : "48453";
  const panelRes = useApi<Envelope<FeaturePanelData>>(
    apiUrl("/features/panel", { geo_id: countyId, as_of: sel.asOf, snapshot_id: sel.snapshot }),
  );
  const btRes = useApi<Envelope<FeatureBacktestData>>(apiUrl("/features/backtest", { snapshot_id: sel.snapshot }));

  if (panelRes.error?.code === "no_feature_panel" && btRes.error?.code === "no_feature_panel") {
    return null;
  }

  return (
    <section aria-label="V13 Point-in-Time County Feature Panel and Research Backtest" className="panel p-4 space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
        <div>
          <h2 className="panel-title">Point-in-Time County Feature Panel &amp; Exploratory Backtest (V13 Research)</h2>
          <p className="text-xs text-ink-2">
            10 county covariates across 5 families computed strictly from releases known on the as-of date.{" "}
            <strong>Research only — not a live forecast.</strong>
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5 text-xs">
          {[
            ["county:48453", "Travis TX (48453)"],
            ["county:17043", "DuPage IL (17043)"],
            ["county:08001", "Adams CO (08001)"],
          ].map(([g, lbl]) => (
            <button key={g} type="button" className="btn-terminal py-0.5 text-[11px]" onClick={() => sel.update({ geo: g })}>
              {lbl}
            </button>
          ))}
        </div>
      </div>

      <Async state={panelRes} empty="No point-in-time county feature values for this geography at the selected as-of date.">
        {(env) => (
          <div className="space-y-2">
            <p className="text-xs text-ink-2">
              County <code>{env.data.geo_id}</code> · Panel date <strong className="text-ink">{formatDate(env.data.as_of)}</strong> (
              {env.data.features.length} features observed on or before cut-off)
            </p>
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Family</th>
                    <th scope="col">Feature</th>
                    <th scope="col" className="num">Value</th>
                    <th scope="col">Data Period</th>
                    <th scope="col">Known From</th>
                    <th scope="col">Clock</th>
                  </tr>
                </thead>
                <tbody>
                  {env.data.features.map((ft) => (
                    <tr key={ft.feature}>
                      <td className="text-xs text-ink-2">{ft.family.replaceAll("_", " ")}</td>
                      <td className="font-mono text-xs">{ft.feature}</td>
                      <td className="num tabular text-xs font-semibold">{ft.value !== null ? ft.value.toFixed(2) : "—"}</td>
                      <td className="tabular text-xs">{formatDate(ft.period_end)}</td>
                      <td className="tabular text-xs">{formatDate(ft.known_from)}</td>
                      <td className="font-mono text-[11px] text-ink-2">{ft.clock}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Async>

      <Async state={btRes} empty="">
        {(env) => (
          <div className="space-y-2 border-t border-line pt-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
              <span className="font-semibold text-ink">
                QCEW Employment Growth (+{env.data.backtest.horizon_quarters}Q) Research Backtest — {env.data.backtest.cases.toLocaleString()} cases across{" "}
                {env.data.backtest.counties.toLocaleString()} counties ({env.data.backtest.origins} origins from {env.data.backtest.test_from})
              </span>
              <span className="font-mono text-[11px] text-ink-2">clock: {env.data.clock} · v{env.data.panel_version}</span>
            </div>
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Model</th>
                    <th scope="col" className="num">Cases</th>
                    <th scope="col" className="num">MAE (pp)</th>
                    <th scope="col" className="num">RMSE (pp)</th>
                    <th scope="col" className="num">Skill vs Persistence</th>
                    <th scope="col" className="num">DM p-value</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(env.data.backtest.models).map(([name, m]) => (
                    <tr key={name}>
                      <td className="font-mono text-xs">{name}</td>
                      <td className="num tabular">{m.cases.toLocaleString()}</td>
                      <td className="num tabular">{m.mae !== null ? m.mae.toFixed(3) : "—"}</td>
                      <td className="num tabular">{m.rmse !== null ? m.rmse.toFixed(3) : "—"}</td>
                      <td className="num tabular font-semibold">
                        {m.mae_skill_vs_persistence !== null ? `${(m.mae_skill_vs_persistence * 100).toFixed(1)}%` : "—"}
                      </td>
                      <td className="num tabular">{pval(m.dm_p)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Notice kind="warning" title="Exploratory Backtest &amp; Revision Clock Disclosure">
              <ul className="list-disc pl-4 space-y-0.5 text-[11px]">
                {env.data.backtest.notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            </Notice>
          </div>
        )}
      </Async>
    </section>
  );
}

function Prospective() {
  const sel = useSelection();
  const r = useApi<Envelope<ProspectiveData>>(sel.asOf ? null : apiUrl("/forecasts/prospective", { snapshot_id: sel.snapshot }));
  if (sel.asOf) return null;
  return (
    <Async state={r} empty="">
      {(env) => {
        const rows = Object.entries(env.data.targets).flatMap(([t, hs]) => hs.map((h) => ({ target: t, ...h })));
        const matured = rows.reduce((n, x) => n + x.matured, 0);
        const problems = env.data.integrity_problems ?? [];
        return (
          <section aria-label="Real-time record" className="panel p-4 space-y-2.5">
            <h2 className="panel-title">Real-time record</h2>
            {problems.length ? (
              <p role="alert" className="text-sm text-critical" data-testid="ledger-integrity">
                {problems.length} ledger file{problems.length === 1 ? "" : "s"} failed the integrity check and {problems.length === 1 ? "is" : "are"} not
                scored: {problems.map((p) => `${p.file} (${p.problem.replaceAll("_", " ")})`).join(", ")}.
              </p>
            ) : null}
            {matured === 0 ? (
              <p className="text-xs text-ink-2" data-testid="prospective-empty">
                No forecast has matured yet. The ledger has recorded {env.data.ledger_files.toLocaleString()} issue{env.data.ledger_files === 1 ? "" : "s"}
                {env.data.first_snapshot ? <> since snapshot <code>{env.data.first_snapshot}</code></> : null}; each is scored once its outcome is published.
              </p>
            ) : null}
            {rows.length ? (
              <div className="overflow-x-auto">
                <table className="data" data-testid="prospective-table">
                  <thead>
                    <tr>
                      <th scope="col">Target</th>
                      <th scope="col" className="num">Horizon</th>
                      <th scope="col" className="num">Matured</th>
                      <th scope="col" className="num">Pending</th>
                      <th scope="col">Next target period</th>
                      <th scope="col" className="num">80% interval coverage</th>
                      <th scope="col" className="num">Skill vs naive</th>
                      <th scope="col" className="num">p-value</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((x) => (
                      <tr key={`${x.target}-${x.horizon}`}>
                        <td>{x.target.replaceAll("_", " ")}</td>
                        <td className="num">{x.horizon}</td>
                        <td className="num">{x.matured.toLocaleString()}</td>
                        <td className="num">{(x.pending ?? 0).toLocaleString()}</td>
                        <td>{x.next_target_period ?? "—"}</td>
                        <td className="num">{pct(x.interval_coverage)}</td>
                        <td className="num">{pct(x.skill_vs_naive)}</td>
                        <td className="num">{pval(x.dm_pvalue_vs_naive)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
            <ul className="list-disc pl-5 text-xs text-ink-2">
              {env.notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </section>
        );
      }}
    </Async>
  );
}
