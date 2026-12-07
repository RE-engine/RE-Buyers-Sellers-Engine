"use client";

import { Async } from "@/components/Async";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatValue } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, MortgageScenario } from "@/types/api";

const FIELDS = [
  { key: "rate_pct", label: "Interest rate (%)", required: true, step: "0.01" },
  { key: "down_payment_pct", label: "Down payment (%)", def: "20", step: "0.1" },
  { key: "term_years", label: "Term (years)", def: "30", step: "1" },
  { key: "price", label: "Home price ($, blank = market median)", step: "1000" },
  { key: "income", label: "Household income ($/yr, blank = market median)", step: "1000" },
  { key: "tax_rate_pct", label: "Property tax (% of price/yr)", step: "0.01" },
  { key: "insurance_annual", label: "Insurance ($/yr)", step: "100" },
  { key: "hoa_monthly", label: "HOA ($/month)", step: "10" },
] as const;

const usd = (v: number | null | undefined) => formatValue(v ?? null, "USD");
const pct = (v: number | null | undefined) => formatValue(v ?? null, "percent");

export default function ScenariosPage() {
  const sel = useSelection();
  const params = Object.fromEntries(FIELDS.map((f) => [f.key, sel.get(f.key)]));
  const ready = !!params.rate_pct && (!!sel.geo || !!params.price);
  const r = useApi<Envelope<MortgageScenario>>(
    ready ? apiUrl("/scenarios/mortgage", { ...params, geo_type: sel.geo?.type ?? null, geo_id: sel.geo?.id ?? null, ...sel.apiParams }) : null,
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Mortgage Affordability Scenario</h1>
          <p className="text-xs text-ink-2">Deterministic payment and income-burden stress testing anchored on ACS market medians or custom inputs.</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-ink-2">Quick rate:</span>
          {["5.5", "6.0", "6.5", "7.0"].map((rt) => (
            <button
              key={rt}
              type="button"
              className={`rounded border px-2 py-0.5 tabular ${
                params.rate_pct === rt ? "border-accent bg-accent-soft text-ink" : "border-axis bg-surface text-ink-2 hover:text-ink"
              }`}
              onClick={() => sel.update({ rate_pct: rt })}
            >
              {rt}%
            </button>
          ))}
        </div>
      </div>

      <Notice kind="experimental" title="Scenario, not a forecast">
        Arithmetic on the inputs you give, not a forecast. No interest rate is assumed: enter one. Costs you leave blank are excluded, not estimated.
      </Notice>

      <form
        aria-label="Scenario inputs"
        className="panel grid grid-cols-1 gap-3 p-3 sm:grid-cols-2 lg:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          const fd = new FormData(e.currentTarget);
          sel.update(Object.fromEntries(FIELDS.map((f) => [f.key, String(fd.get(f.key) ?? "").trim() || null])));
        }}
      >
        {FIELDS.map((f) => (
          <label key={f.key} className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            {f.label}
            <input
              name={f.key}
              type="number"
              min="0"
              step={f.step}
              required={"required" in f}
              defaultValue={params[f.key] ?? ("def" in f ? f.def : "")}
              className="control-input tabular"
            />
          </label>
        ))}
        <div className="flex items-end gap-2">
          <button type="submit" className="btn-terminal border-accent bg-accent-soft font-semibold">
            Calculate
          </button>
        </div>
      </form>

      {!sel.geo && !params.price && <p className="text-sm text-ink-2">Select a market to start from its ACS medians, or enter a price.</p>}

      {ready && (
        <Async state={r} empty="No result.">
          {(env) => {
            const d = env.data;
            const burden = d.burden_pct ?? 0;
            const gaugePct = Math.min(100, Math.max(0, (burden / 50) * 100));
            return (
              <div className="space-y-3" data-testid="scenario-result">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <section aria-label="Monthly cost" className="kpi-tile">
                    <h2 className="kpi-label">Monthly cost (included items)</h2>
                    <p className="kpi-value">{usd(d.monthly.total)}</p>
                    <p className="mt-1 text-xs text-ink-2">
                      Principal and interest {usd(d.monthly.principal_interest)} on a {usd(d.loan_amount)} loan
                      {d.monthly.property_tax !== null && <>, tax {usd(d.monthly.property_tax)}</>}
                      {d.monthly.insurance !== null && <>, insurance {usd(d.monthly.insurance)}</>}
                      {d.monthly.hoa !== null && <>, HOA {usd(d.monthly.hoa)}</>}
                    </p>
                  </section>
                  <section aria-label="Cost burden" className="kpi-tile">
                    <h2 className="kpi-label">Share of gross income</h2>
                    <p className={`kpi-value ${d.cost_burdened ? "text-critical" : "text-good"}`}>{pct(d.burden_pct)}</p>
                    {d.burden_pct !== null && (
                      <div className="relative mt-2 h-2 w-full rounded bg-surface-2 border border-line" aria-hidden="true">
                        <div className={`h-full rounded ${d.cost_burdened ? "bg-critical" : "bg-good"}`} style={{ width: `${gaugePct}%` }} />
                        <div className="absolute top-[-3px] bottom-[-3px] w-0.5 bg-warn" style={{ left: `${(d.burden_threshold_pct / 50) * 100}%` }} />
                      </div>
                    )}
                    <p className="mt-1.5 text-xs text-ink-2">
                      {d.burden_pct === null
                        ? "Unavailable: no income given"
                        : d.cost_burdened
                          ? `Above the ${d.burden_threshold_pct}% cost-burden line`
                          : `At or below the ${d.burden_threshold_pct}% cost-burden line`}
                      {d.input_range?.low != null && d.input_range.high != null && (
                        <> · {pct(d.input_range.low)}–{pct(d.input_range.high)} across the medians&apos; 90% margins of error</>
                      )}
                    </p>
                  </section>
                  <section aria-label="Price at threshold" className="kpi-tile">
                    <h2 className="kpi-label">Price at a {d.burden_threshold_pct}% burden</h2>
                    <p className="kpi-value">{d.price_at_threshold !== null && Number.isFinite(d.price_at_threshold) ? usd(d.price_at_threshold) : "Unavailable"}</p>
                    <p className="mt-1 text-xs text-ink-2">Same rate, down payment and included costs</p>
                  </section>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-2">
                  <div>
                    <p className="text-ink">
                      Price {usd(d.inputs.price)} ({d.inputs.price_source === "user" ? "entered" : "ACS median home value"}) · income{" "}
                      {d.inputs.income === null ? "not given" : `${usd(d.inputs.income)} (${d.inputs.income_source === "user" ? "entered" : "ACS median household income"})`}
                      {d.seed && (
                        <>
                          {" "}
                          · release <code>{d.seed.price.release_id}</code>, {d.seed.price.period_label}
                        </>
                      )}
                    </p>
                    <p className="mt-0.5">Excluded: {d.excluded_costs.join(", ")}.</p>
                  </div>
                  {d.sensitivity && (
                    <button
                      type="button"
                      className="btn-terminal"
                      onClick={() => {
                        const headers = ["price_usd", "scale", ...d.sensitivity!.rates_pct.map((rt) => `rate_${rt}_pct_burden`)];
                        const rows = d.sensitivity!.burden_pct.map((row, i) => [
                          Math.round(d.inputs.price * d.sensitivity!.price_scales[i]),
                          d.sensitivity!.price_scales[i],
                          ...row,
                        ]);
                        downloadCsv(
                          `scenario-sensitivity.csv`,
                          buildCsv(headers, rows, { snapshotId: env.snapshot_id, disclaimer: "Scenario arithmetic, not a forecast" }),
                        );
                      }}
                    >
                      Export Sensitivity CSV
                    </button>
                  )}
                </div>

                {d.sensitivity && (
                  <section aria-label="Sensitivity" className="panel overflow-hidden">
                    <div className="panel-header">
                      <h2 className="panel-title">Share of income by rate and price</h2>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="data">
                        <thead>
                          <tr>
                            <th scope="col">Price</th>
                            {d.sensitivity.rates_pct.map((rt) => (
                              <th key={rt} scope="col" className="num">
                                {pct(rt)} rate
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {d.sensitivity.burden_pct.map((row, i) => (
                            <tr key={i}>
                              <th scope="row" className="!font-normal !normal-case !tracking-normal !text-ink">
                                {usd(d.inputs.price * d.sensitivity!.price_scales[i])} ({d.sensitivity!.price_scales[i] === 1 ? "as given" : `${d.sensitivity!.price_scales[i] > 1 ? "+" : ""}${Math.round((d.sensitivity!.price_scales[i] - 1) * 100)}%`})
                              </th>
                              {row.map((v, j) => (
                                <td key={j} className={`num ${v !== null && v > d.burden_threshold_pct ? "text-critical font-semibold" : "text-good"}`}>
                                  {pct(v)}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}
                <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            );
          }}
        </Async>
      )}
    </div>
  );
}
