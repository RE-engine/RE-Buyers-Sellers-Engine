"use client";

import { Async } from "@/components/Async";
import { Notice, QualityNotice } from "@/components/QualityNotice";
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
  const control = "rounded-md border border-axis bg-surface px-2 py-1.5 text-sm text-ink";

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Mortgage scenario</h1>
      <Notice kind="experimental" title="Scenario, not a forecast">
        Arithmetic on the inputs you give, not a forecast. No interest rate is assumed: enter one. Costs you leave blank are excluded, not estimated.
      </Notice>
      <form
        aria-label="Scenario inputs"
        className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          const fd = new FormData(e.currentTarget);
          sel.update(Object.fromEntries(FIELDS.map((f) => [f.key, String(fd.get(f.key) ?? "").trim() || null])));
        }}
      >
        {FIELDS.map((f) => (
          <label key={f.key} className="flex flex-col gap-1 text-xs text-ink-2">
            {f.label}
            <input
              name={f.key}
              type="number"
              min="0"
              step={f.step}
              required={"required" in f}
              defaultValue={params[f.key] ?? ("def" in f ? f.def : "")}
              className={control}
            />
          </label>
        ))}
        <div className="flex items-end">
          <button type="submit" className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white">
            Calculate
          </button>
        </div>
      </form>
      {!sel.geo && !params.price && <p className="text-sm text-ink-2">Select a market to start from its ACS medians, or enter a price.</p>}
      {ready && (
        <Async state={r} empty="No result.">
          {(env) => {
            const d = env.data;
            return (
              <div className="space-y-3" data-testid="scenario-result">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <section aria-label="Monthly cost" className="rounded-lg border border-line bg-surface p-3">
                    <h2 className="text-xs font-semibold text-ink-2">Monthly cost (included items)</h2>
                    <p className="text-2xl font-semibold">{usd(d.monthly.total)}</p>
                    <p className="text-xs text-ink-2">
                      Principal and interest {usd(d.monthly.principal_interest)} on a {usd(d.loan_amount)} loan
                      {d.monthly.property_tax !== null && <>, tax {usd(d.monthly.property_tax)}</>}
                      {d.monthly.insurance !== null && <>, insurance {usd(d.monthly.insurance)}</>}
                      {d.monthly.hoa !== null && <>, HOA {usd(d.monthly.hoa)}</>}
                    </p>
                  </section>
                  <section aria-label="Cost burden" className="rounded-lg border border-line bg-surface p-3">
                    <h2 className="text-xs font-semibold text-ink-2">Share of gross income</h2>
                    <p className="text-2xl font-semibold">{pct(d.burden_pct)}</p>
                    <p className="text-xs text-ink-2">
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
                  <section aria-label="Price at threshold" className="rounded-lg border border-line bg-surface p-3">
                    <h2 className="text-xs font-semibold text-ink-2">Price at a {d.burden_threshold_pct}% burden</h2>
                    <p className="text-2xl font-semibold">{d.price_at_threshold !== null && Number.isFinite(d.price_at_threshold) ? usd(d.price_at_threshold) : "Unavailable"}</p>
                    <p className="text-xs text-ink-2">Same rate, down payment and included costs</p>
                  </section>
                </div>
                <p className="text-sm">
                  Price {usd(d.inputs.price)} ({d.inputs.price_source === "user" ? "entered" : "ACS median home value"}) · income{" "}
                  {d.inputs.income === null ? "not given" : `${usd(d.inputs.income)} (${d.inputs.income_source === "user" ? "entered" : "ACS median household income"})`}
                  {d.seed && (
                    <>
                      {" "}
                      · release <code>{d.seed.price.release_id}</code>, {d.seed.price.period_label}
                    </>
                  )}
                </p>
                <p className="text-xs text-ink-2">Excluded: {d.excluded_costs.join(", ")}.</p>
                {d.sensitivity && (
                  <section aria-label="Sensitivity">
                    <h2 className="mb-1 text-sm font-semibold">Share of income by rate and price</h2>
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
                            <th scope="row">
                              {usd(d.inputs.price * d.sensitivity!.price_scales[i])} ({d.sensitivity!.price_scales[i] === 1 ? "as given" : `${d.sensitivity!.price_scales[i] > 1 ? "+" : ""}${Math.round((d.sensitivity!.price_scales[i] - 1) * 100)}%`})
                            </th>
                            {row.map((v, j) => (
                              <td key={j} className="num">
                                {pct(v)}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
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
