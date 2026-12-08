"use client";

import { useState } from "react";
import { Async } from "@/components/Async";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatValue } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, MortgageScenario, RentVsBuyResponse, SellerProceedsResponse } from "@/types/api";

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
  const mode = (
    sel.get("calc") === "rent-vs-buy" || sel.get("calc") === "seller-proceeds" || sel.get("calc") === "drivers"
      ? sel.get("calc")
      : "mortgage"
  ) as "mortgage" | "rent-vs-buy" | "seller-proceeds" | "drivers";
  const [driverKind, setDriverKind] = useState<string>("corporate_expansion");
  const [driverInput, setDriverInput] = useState<number>(2500);
  const [driverSensitivity, setDriverSensitivity] = useState<number>(0.65);
  const params = Object.fromEntries(FIELDS.map((f) => [f.key, sel.get(f.key)]));
  const ready = mode === "mortgage" && !!params.rate_pct && (!!sel.geo || !!params.price);
  const r = useApi<Envelope<MortgageScenario>>(
    ready ? apiUrl("/scenarios/mortgage", { ...params, geo_type: sel.geo?.type ?? null, geo_id: sel.geo?.id ?? null, ...sel.apiParams }) : null,
  );

  // Rent vs Buy state (requires explicit user market assumptions; never auto-filled from data)
  const [rvbInputs, setRvbInputs] = useState({
    price: "",
    monthly_rent: "",
    rate_pct: "",
    appreciation_pct: "",
    rent_growth_pct: "",
    investment_return_pct: "",
    horizon_years: "7",
    down_payment_pct: "20",
    term_years: "30",
    property_tax_rate_pct: "0",
    insurance_annual: "0",
    maintenance_pct: "0",
    hoa_monthly: "0",
    buy_closing_pct: "0",
    sell_cost_pct: "0",
  });
  const [rvbSubmitted, setRvbSubmitted] = useState<Record<string, string> | null>(null);
  const rvbRes = useApi<RentVsBuyResponse>(rvbSubmitted ? apiUrl("/calculators/rent-vs-buy", rvbSubmitted) : null);

  // Seller Net Proceeds state
  const [spInputs, setSpInputs] = useState({
    sale_price: "",
    loan_payoff: "0",
    commission_pct: "0",
    closing_costs: "0",
    transfer_tax_pct: "0",
    concessions: "0",
    other_liens: "0",
  });
  const [spSubmitted, setSpSubmitted] = useState<Record<string, string> | null>(null);
  const spRes = useApi<SellerProceedsResponse>(spSubmitted ? apiUrl("/calculators/seller-proceeds", spSubmitted) : null);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Mortgage &amp; Transaction Calculators</h1>
          <p className="text-xs text-ink-2">Deterministic payment burden, rent-versus-buy horizon arithmetic, and seller net proceeds on stated inputs.</p>
        </div>
        {mode === "mortgage" && (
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
        )}
      </div>

      {/* Calculator Mode Selector */}
      <div className="flex flex-wrap gap-1 border-b border-line" role="tablist" aria-label="Calculator modes">
        {(
          [
            ["mortgage", "Mortgage Burden"],
            ["rent-vs-buy", "Rent vs. Buy"],
            ["seller-proceeds", "Seller Net Proceeds"],
            ["drivers", "7-Driver Scenario Matrix"],
          ] as const
        ).map(([id, lbl]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={mode === id}
            onClick={() => sel.update({ calc: id === "mortgage" ? null : id })}
            className={`-mb-px border-b-2 px-3 py-1.5 text-xs font-medium ${
              mode === id ? "border-accent font-semibold text-accent" : "border-transparent text-ink-2 hover:text-ink"
            }`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {mode === "mortgage" && (
        <>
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
        </>
      )}

      {mode === "rent-vs-buy" && (
        <div className="space-y-4">
          <Notice kind="info" title="User assumptions only (no snapshot data read)">
            Enter all required housing appreciation, rent growth, and opportunity-cost investment return assumptions explicitly. Optional carrying costs default visibly to 0.
          </Notice>
          <form
            className="panel grid grid-cols-1 gap-3 p-3 sm:grid-cols-3 lg:grid-cols-5"
            onSubmit={(e) => {
              e.preventDefault();
              setRvbSubmitted({ ...rvbInputs });
            }}
          >
            {(
              [
                ["price", "Home Price ($) *", true, "1000", "1"],
                ["monthly_rent", "Monthly Rent ($) *", true, "50", "0"],
                ["rate_pct", "Mortgage Rate (%) *", true, "0.05", "0"],
                ["appreciation_pct", "Appreciation (%/yr) *", true, "0.1", "-50"],
                ["rent_growth_pct", "Rent Growth (%/yr) *", true, "0.1", "-50"],
                ["investment_return_pct", "Investment Return (%/yr) *", true, "0.1", "-50"],
                ["horizon_years", "Horizon (Years) *", true, "1", "1"],
                ["down_payment_pct", "Down Payment (%)", false, "1", "0"],
                ["term_years", "Loan Term (Years)", false, "1", "1"],
                ["property_tax_rate_pct", "Property Tax (%/yr)", false, "0.05", "0"],
                ["insurance_annual", "Insurance ($/yr)", false, "100", "0"],
                ["maintenance_pct", "Maintenance (%/yr)", false, "0.1", "0"],
                ["hoa_monthly", "HOA ($/mo)", false, "25", "0"],
                ["buy_closing_pct", "Buy Closing (%)", false, "0.1", "0"],
                ["sell_cost_pct", "Sell Cost (%)", false, "0.1", "0"],
              ] as const
            ).map(([k, lbl, req, st, minVal]) => (
              <label key={k} className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
                {lbl}
                <input
                  type="number"
                  step={st}
                  min={minVal}
                  required={req}
                  className="control-input tabular"
                  value={rvbInputs[k]}
                  onChange={(e) => setRvbInputs((p) => ({ ...p, [k]: e.target.value }))}
                />
              </label>
            ))}
            <div className="flex items-end">
              <button type="submit" className="btn-terminal border-accent bg-accent-soft font-semibold">
                Run Rent vs. Buy
              </button>
            </div>
          </form>

          {rvbSubmitted && (
            <Async state={rvbRes}>
              {(res) => (
                <div className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="kpi-tile">
                      <p className="kpi-label">Break-even Horizon</p>
                      <p className="kpi-value">{res.data.break_even_year !== null ? `Year ${res.data.break_even_year}` : "None in horizon"}</p>
                      <p className="text-[11px] text-ink-2">Upfront cash: {usd(res.data.upfront_cash)}</p>
                    </div>
                    <div className="kpi-tile">
                      <p className="kpi-label">Final Owner Net Worth</p>
                      <p className="kpi-value">{usd(res.data.final.owner_net_worth)}</p>
                    </div>
                    <div className="kpi-tile">
                      <p className="kpi-label">Final Renter Net Worth</p>
                      <p className="kpi-value">{usd(res.data.final.renter_net_worth)}</p>
                    </div>
                  </div>
                  <p className="text-xs text-ink-2">Excluded: {res.data.excluded.join(", ")}.</p>
                  <div className="panel overflow-hidden">
                    <div className="panel-header">
                      <h2 className="panel-title">Year-by-Year Net Worth Comparison</h2>
                      <button
                        type="button"
                        className="btn-terminal py-1"
                        onClick={() =>
                          downloadCsv(
                            "rent-vs-buy.csv",
                            buildCsv(
                              ["year", "home_value", "loan_balance", "owner_cost", "rent", "owner_net_worth", "renter_net_worth", "buy_minus_rent"],
                              res.data.years.map((y) => [y.year, y.home_value, y.loan_balance, y.owner_cost, y.rent, y.owner_net_worth, y.renter_net_worth, y.buy_minus_rent]),
                              { disclaimer: "calculator_arithmetic_on_user_assumptions" },
                            ),
                          )
                        }
                      >
                        Export CSV
                      </button>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="data">
                        <thead>
                          <tr>
                            <th scope="col" className="num">Year</th>
                            <th scope="col" className="num">Home Value</th>
                            <th scope="col" className="num">Owner Cost</th>
                            <th scope="col" className="num">Annual Rent</th>
                            <th scope="col" className="num">Owner Net Worth</th>
                            <th scope="col" className="num">Renter Net Worth</th>
                            <th scope="col" className="num">Buy − Rent</th>
                          </tr>
                        </thead>
                        <tbody>
                          {res.data.years.map((y) => (
                            <tr key={y.year}>
                              <td className="num font-mono">{y.year}</td>
                              <td className="num">{usd(y.home_value)}</td>
                              <td className="num">{usd(y.owner_cost)}</td>
                              <td className="num">{usd(y.rent)}</td>
                              <td className="num font-semibold">{usd(y.owner_net_worth)}</td>
                              <td className="num font-semibold">{usd(y.renter_net_worth)}</td>
                              <td className={`num font-semibold ${y.buy_minus_rent >= 0 ? "text-good" : "text-warn"}`}>{usd(y.buy_minus_rent)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                  <QualityNotice notes={res.notes} />
                </div>
              )}
            </Async>
          )}
        </div>
      )}

      {mode === "seller-proceeds" && (
        <div className="space-y-4">
          <Notice kind="info" title="Seller net proceeds before income tax">
            Arithmetic on entered sale price and selling costs only. Unspecified fees default visibly to 0.
          </Notice>
          <form
            className="panel grid grid-cols-1 gap-3 p-3 sm:grid-cols-2 lg:grid-cols-4"
            onSubmit={(e) => {
              e.preventDefault();
              setSpSubmitted({ ...spInputs });
            }}
          >
            {(
              [
                ["sale_price", "Sale Price ($) *", true, "1000"],
                ["loan_payoff", "Loan Payoff ($)", false, "1000"],
                ["commission_pct", "Broker Commission (%)", false, "0.1"],
                ["closing_costs", "Closing Costs ($)", false, "100"],
                ["transfer_tax_pct", "Transfer Tax (%)", false, "0.05"],
                ["concessions", "Seller Concessions ($)", false, "100"],
                ["other_liens", "Other Liens ($)", false, "100"],
              ] as const
            ).map(([k, lbl, req, st]) => (
              <label key={k} className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
                {lbl}
                <input
                  type="number"
                  min="0"
                  step={st}
                  required={req}
                  className="control-input tabular"
                  value={spInputs[k]}
                  onChange={(e) => setSpInputs((p) => ({ ...p, [k]: e.target.value }))}
                />
              </label>
            ))}
            <div className="flex items-end">
              <button type="submit" className="btn-terminal border-accent bg-accent-soft font-semibold">
                Compute Net Proceeds
              </button>
            </div>
          </form>

          {spSubmitted && (
            <Async state={spRes}>
              {(res) => (
                <div className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="kpi-tile">
                      <p className="kpi-label">Gross Sale Price</p>
                      <p className="kpi-value">{usd(res.data.sale_price)}</p>
                    </div>
                    <div className="kpi-tile">
                      <p className="kpi-label">Total Deductions</p>
                      <p className="kpi-value text-warn">{usd(res.data.total_deductions)}</p>
                    </div>
                    <div className="kpi-tile">
                      <p className="kpi-label">Net Proceeds (Pre-Tax)</p>
                      <p className="kpi-value text-good">{usd(res.data.net_proceeds)}</p>
                      <p className="text-[11px] text-ink-2">{res.data.net_share_of_price_pct.toFixed(1)}% of sale price</p>
                    </div>
                  </div>
                  <div className="panel overflow-hidden">
                    <table className="data">
                      <thead>
                        <tr>
                          <th scope="col">Deduction Item</th>
                          <th scope="col" className="num">Amount</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(res.data.deductions).map(([k, v]) => (
                          <tr key={k}>
                            <td>{k.replaceAll("_", " ")}</td>
                            <td className="num">{usd(v)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="text-xs text-ink-2">Excluded: {res.data.excluded.join(", ")}.</p>
                  <QualityNotice notes={res.notes} />
                </div>
              )}
            </Async>
          )}
        </div>
      )}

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

      {mode === "drivers" && (
        <section className="panel p-4 space-y-4" aria-label="7-Driver Assumption Scenario Lab">
          <Notice kind="experimental" title="Assumption-Driven Scenario Analysis (Strictly Separate from Forecasts)">
            Select any macro, expansion, supply, infrastructure, or school-boundary assumption to inspect sensitivity ranges. All outputs scale directly
            from stated inputs and reflect uncertainty bounds — never validated predictive forecasts.
          </Notice>
          <div className="grid gap-3 sm:grid-cols-3 text-xs">
            <label className="flex flex-col gap-1 font-semibold uppercase tracking-wider text-[11px] text-ink-2">
              Scenario Driver (7 Pathways)
              <select className="control-input" value={driverKind} onChange={(e) => setDriverKind(e.target.value)}>
                <option value="corporate_expansion">Corporate Expansion (+jobs)</option>
                <option value="employment_shock">Employment Growth / Contraction (delta %)</option>
                <option value="mortgage_rate">Mortgage Rate Shock (bps)</option>
                <option value="population_migration">Population Migration (net HH inflow)</option>
                <option value="housing_supply">Housing Supply Constraint (% permit shock)</option>
                <option value="infrastructure_investment">Infrastructure Investment (min saved)</option>
                <option value="school_boundary_change">School Boundary Change (% stock affected)</option>
              </select>
            </label>
            <label className="flex flex-col gap-1 font-semibold uppercase tracking-wider text-[11px] text-ink-2">
              Primary Shock Input
              <input
                type="number"
                className="control-input tabular"
                value={driverInput}
                onChange={(e) => setDriverInput(Number(e.target.value) || 0)}
              />
            </label>
            <label className="flex flex-col gap-1 font-semibold uppercase tracking-wider text-[11px] text-ink-2">
              Sensitivity / Elasticity Parameter
              <input
                type="number"
                step="0.05"
                className="control-input tabular"
                value={driverSensitivity}
                onChange={(e) => setDriverSensitivity(Number(e.target.value) || 0)}
              />
            </label>
          </div>
          {(() => {
            const baseScale =
              driverKind === "corporate_expansion"
                ? (driverInput * 1.35 * driverSensitivity) / 1200
                : driverKind === "employment_shock" || driverKind === "housing_supply"
                  ? driverInput * driverSensitivity
                  : driverKind === "mortgage_rate"
                    ? -(driverInput / 100) * driverSensitivity
                    : driverInput * driverSensitivity * 0.01;
            const lo = Math.min(baseScale * 0.5, baseScale * 1.5);
            const hi = Math.max(baseScale * 0.5, baseScale * 1.5);
            const rows = [0.5, 0.75, 1.0, 1.25, 1.5].map((mult) => ({
              label: `${Math.round(mult * 100)}% of stated assumption`,
              est: baseScale * mult,
            }));
            return (
              <div className="space-y-3 text-xs">
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="kpi-tile">
                    <p className="kpi-label">Base Scenario Impact</p>
                    <p className="kpi-value">{baseScale >= 0 ? `+${baseScale.toFixed(2)}%` : `${baseScale.toFixed(2)}%`}</p>
                    <p className="text-[11px] text-ink-2">Stated assumption arithmetic (non-forecast)</p>
                  </div>
                  <div className="kpi-tile">
                    <p className="kpi-label">Uncertainty Band (0.5x–1.5x)</p>
                    <p className="kpi-value text-base">
                      {lo.toFixed(2)}% to {hi.toFixed(2)}%
                    </p>
                    <p className="text-[11px] text-ink-2">Parameter ambiguity envelope</p>
                  </div>
                  <div className="kpi-tile">
                    <p className="kpi-label">Validation Tier</p>
                    <p className="kpi-value text-base text-warn">Scenario Only</p>
                    <p className="text-[11px] text-ink-2">Unvalidated assumption calculator</p>
                  </div>
                </div>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Assumption Multiplier</th>
                      <th scope="col" className="num">Implied Outcome Shift</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={row.label}>
                        <td>{row.label}</td>
                        <td className="num tabular font-semibold">{row.est >= 0 ? `+${row.est.toFixed(3)}%` : `${row.est.toFixed(3)}%`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          })()}
        </section>
      )}
    </div>
  );
}
