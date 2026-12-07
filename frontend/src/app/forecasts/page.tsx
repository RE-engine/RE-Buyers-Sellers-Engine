"use client";

import { Async, useMetrics } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { formatDate, formatGrowth, formatValue, GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection, type GeoRef } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, ForecastRecord, ForecastTarget, GeoType, Series } from "@/types/api";

const STATUS_LABEL: Record<string, string> = {
  passes_backtest_pending_approval: "Passed backtest · pending approval",
  passes_retrospective_backtest_pending_approval: "Passed retrospective backtest · pending approval",
  poor_calibration: "Beats baseline · intervals unreliable",
  skill_not_significant: "Gain over baseline not significant",
  baseline_only: "No skill over naive baseline",
  insufficient_test_origins: "Too little test evidence",
  insufficient_history: "No test evidence",
};
const pval = (p: number | null | undefined) => (p === null || p === undefined ? "—" : p < 0.001 ? "< 0.001" : p.toFixed(3));
const CATEGORY: Record<string, string> = { fhfa_hpi_po_sa: "quarterly", fhfa_hpi_at_nsa: "quarterly" };
const FORECAST_GEOS: GeoType[] = ["nation", "state", "metro", "county"];
const pct = (v: number | null) => (v === null ? "—" : `${(v * 100).toFixed(1)}%`);
const plural = (n: number, unit: string) => `${n} ${unit}${n > 1 ? "s" : ""}`;

export default function ForecastsPage() {
  const sel = useSelection();
  const targets = useApi<Envelope<ForecastTarget[]>>(apiUrl("/forecasts/targets", sel.apiParams));
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Forecasts</h1>
      <Notice kind="experimental" title="Not approved for decisions">
        These are statistical extrapolations checked by walk-forward backtests. No target has owner approval. Property-value horizons stop at
        three quarters (under 12 months). Intervals are 80% ranges from past out-of-sample errors and can miss sudden market changes. This is not an appraisal or a
        price guarantee.
      </Notice>
      <p className="text-sm text-ink-2">Household growth forecasts need a longer run of comparable annual Census estimates.</p>
      {sel.asOf && <Notice kind="info">Forecasts are fitted on the whole snapshot, so they are withheld for dates before the newest data they use.</Notice>}
      <Async state={targets}>
        {(env) => (
          <section>
            <h2 className="mb-2 text-sm font-semibold">Published model by target and horizon, with out-of-sample test results</h2>
            <div className="overflow-x-auto">
              <table className="data bg-surface" data-testid="forecast-targets">
                <thead>
                  <tr>
                    <th scope="col">Target</th>
                    <th scope="col" className="num">Horizon</th>
                    <th scope="col">Model</th>
                    <th scope="col">Validation status</th>
                    <th scope="col" className="num">Test MAE</th>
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
                  {env.data.map((t) => (
                    <tr key={`${t.target}-${t.horizon}`}>
                      <td>{t.target.replaceAll("_", " ")}</td>
                      <td className="num">{plural(t.horizon, t.horizon_unit)}</td>
                      <td>{t.model}</td>
                      <td title={t.status_meaning ?? undefined}>{STATUS_LABEL[t.validation_status] ?? t.validation_status}</td>
                      <td className="num">{pct(t.test_mae)}</td>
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
            <p className="mt-1 text-xs text-ink-2">
              MAE is in growth points. Skill vs naive = 1 − MAE / naive MAE on the same test cases. Coverage should be near 80%; ± is one standard error, clustered by forecast origin because markets share shocks.
            </p>
            <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
          </section>
        )}
      </Async>
      <Prospective />
      <section className="space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <GeoSearch snapshot={sel.snapshot} label="Forecasts for a market" geoTypes={FORECAST_GEOS} onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })} />
          {sel.geo && <p className="text-sm">Showing {GEO_TYPE_LABEL[sel.geo.type].toLowerCase()} {sel.geo.id}</p>}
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
  const hist = useApi<Envelope<Series>>(
    apiUrl(`/geographies/${geo.type}/${geo.id}/series`, { metric, category: CATEGORY[metric] ?? "", ...sel.apiParams }),
  );
  const sorted = [...recs].sort((a, b) => a.horizon - b.horizon);
  const points = sorted.map((r) => ({
    date: r.target_period.slice(0, 10),
    label: r.target_period.slice(0, 10),
    point: r.point_level,
    lower: r.lower_level,
    upper: r.upper_level,
  }));
  // The forecast continues the series it was trained on: the latest segment (latest vintage, current boundaries).
  // Show the last ten years so a sub-year horizon stays readable against long quarterly histories.
  const since = new Date(recs[0].origin_period);
  since.setUTCFullYear(since.getUTCFullYear() - 10);
  const segments = hist.data
    ? hist.data.data.segments.slice(-1).map((sg) => ({ ...sg, points: sg.points.filter((p) => new Date(p.period_end) >= since) }))
    : [];
  const oneModel = new Set(sorted.map((r) => r.model)).size === 1;
  return (
    <article className="rounded-lg border border-line bg-surface p-3" aria-label={`${target} forecast`}>
      <h3 className="text-sm font-semibold">
        {target.replaceAll("_", " ")} · {metrics.name(metric)}
      </h3>
      <p className="text-xs text-ink-2">
        Origin {formatDate(recs[0].origin_period)} (data available {formatDate(recs[0].origin_date)}) · origin level{" "}
        {formatValue(recs[0].origin_level, unit)} · training snapshot <code>{recs[0].training_snapshot}</code>
      </p>
      {segments.length > 0 && (
        <div className="mt-2">
          <LineChart segments={segments} unit={unit} title={`${metrics.name(metric)}: history and forecast`} forecast={points} connected={oneModel} />
        </div>
      )}
      <table className="data mt-2" data-testid="forecast-table">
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
              <td className="num">{formatGrowth(r.point)}</td>
              <td className="num">
                {formatGrowth(r.lower)} to {formatGrowth(r.upper)}
              </td>
              <td className="num">{formatValue(r.point_level, unit)}</td>
              <td>{r.model}</td>
              <td title={r.status_meaning ?? undefined}>{STATUS_LABEL[r.validation_status] ?? r.validation_status}</td>
            </tr>
          ))}
        </tbody>
      </table>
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
          <section aria-label="Real-time record" className="space-y-2">
            <h2 className="text-sm font-semibold">Real-time record</h2>
            {problems.length ? (
              <p role="alert" className="text-sm" data-testid="ledger-integrity">
                {problems.length} ledger file{problems.length === 1 ? "" : "s"} failed the integrity check and {problems.length === 1 ? "is" : "are"} not
                scored: {problems.map((p) => `${p.file} (${p.problem.replaceAll("_", " ")})`).join(", ")}.
              </p>
            ) : null}
            {matured === 0 ? (
              <p className="text-sm text-ink-2" data-testid="prospective-empty">
                No forecast has matured yet. The ledger has recorded {env.data.ledger_files.toLocaleString()} issue{env.data.ledger_files === 1 ? "" : "s"}
                {env.data.first_snapshot ? <> since snapshot <code>{env.data.first_snapshot}</code></> : null}; each is scored once its outcome is published.
              </p>
            ) : null}
            {rows.length ? (
              <table className="data bg-surface" data-testid="prospective-table">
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
