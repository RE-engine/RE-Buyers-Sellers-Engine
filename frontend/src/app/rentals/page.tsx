"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { MetricCard, ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { ServerDistributionPanel } from "@/components/StatCharts";
import { VirtualTable } from "@/components/VirtualTable";
import { formatMoe, formatObservationValue, formatValue, GEO_TYPE_LABEL } from "@/lib/format";
import { geoKey, useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeoType, Observation, Profile, Rankings, Series } from "@/types/api";

const RENTAL_METRICS = [
  "acs_median_gross_rent",
  "acs_median_contract_rent",
  "acs_median_rent_to_income",
  "acs_renter_cost_burden_share",
  "acs_renter_occupied_units",
  "acs_rental_vacancy_rate",
  "census_rental_vacancy_rate",
  "acs_vacancy_rate",
  "acs_average_household_size_renter",
  "acs_median_household_income",
  "acs_median_home_value",
];

export default function RentalsIntelligencePage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const activeGeo = sel.geo ?? { type: "metro" as const, id: "12420" };
  const [rankGeo, setRankGeo] = useState<"state" | "metro" | "county">("metro");
  const [rankOrder, setRankOrder] = useState<"desc" | "asc">("desc");
  const [stateFilter, setStateFilter] = useState("");

  const profile = useApi<Envelope<Profile>>(apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}/profile`, sel.apiParams));
  const rentSeries = useApi<Envelope<Series>>(
    apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}/series`, { metric: "acs_median_gross_rent", ...sel.apiParams }),
  );
  const rankings = useApi<Envelope<Rankings>>(
    apiUrl("/rankings", {
      metric: "acs_median_gross_rent",
      geo_type: rankGeo,
      state: rankGeo === "county" && /^\d{2}$/.test(stateFilter) ? stateFilter : null,
      order: rankOrder,
      limit: 100,
      ...sel.apiParams,
    }),
  );

  // Probe optional HUD FMR endpoint if backend enables it
  const hudProbe = useApi<Envelope<Observation[]>>(
    apiUrl("/observations", { geo_type: activeGeo.type, geo_id: activeGeo.id, metric: "hud_fmr_2br", ...sel.apiParams }),
  );
  const hudActive = Boolean(hudProbe.data && hudProbe.data.data.length > 0 && !hudProbe.error);

  const allObs = useMemo(() => (profile.data ? Object.values(profile.data.data).flat() : []), [profile.data]);
  const hasAcs1 = allObs.some((o) => o.product === "acs1");
  const acsProd = hasAcs1 ? "acs1" : "acs5";
  const pick = (code: string) => allObs.find((o) => o.metric_code === code && o.category === "" && (o.source_id !== "acs" || o.product === acsProd));

  const rentObs = pick("acs_median_gross_rent");
  const burdenObs = pick("acs_renter_cost_burden_share");
  const incomeObs = pick("acs_median_household_income");
  const valueObs = pick("acs_median_home_value");

  const priceToAnnualRent =
    rentObs?.value && valueObs?.value && !rentObs.quality_flags.includes("top_coded") && !valueObs.quality_flags.includes("top_coded")
      ? valueObs.value / (rentObs.value * 12)
      : null;

  return (
    <div className="space-y-5 min-w-0">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Nationwide Rental Market Intelligence</h1>
          <p className="text-xs text-ink-2">
            Tenant-reported median gross rent (ACS B25064), renter cost burden, vacancy, cap-code handling, and HUD FMR / asking-rent taxonomy.
          </p>
        </div>
        <Link href={sel.href("/scenarios/", { calc: "rent-vs-buy", geo: geoKey(activeGeo) })} className="btn-terminal border-accent bg-accent-soft text-xs font-semibold">
          Open Rent vs. Buy Calculator →
        </Link>
      </div>

      <Notice kind="info" title="Rental Measure Distinction (Gross Rent vs. Program Benchmarks vs. Asking Rents)">
        <strong>ACS Median Gross Rent (B25064, live nationwide)</strong> measures contract rent plus estimated utilities paid by{" "}
        <em>current cash-paying tenants</em>—it is not a vacant-unit asking rent or property-specific rent.{" "}
        <strong>HUD Fair Market Rents (FMR / SAFMR)</strong> are 40th-percentile administrative program standards (awaiting Owner Decision 24 /{" "}
        <code>HUD_API_TOKEN</code>). <strong>ZORI / Apartment List</strong> measure asking or new-lease repeat rents (subject to commercial licensing).
        Never auto-substitute market median gross rent for a specific property&apos;s expected rent in underwriting.
      </Notice>

      <div className="panel p-4 space-y-3">
        <GeoBreadcrumbs geoType={activeGeo.type} geoId={activeGeo.id} geoName={allObs[0]?.geo_name} />
        <div className="flex flex-wrap items-end justify-between gap-3">
          <GeoSearch snapshot={sel.snapshot} label="Switch rental market" onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })} />
          <div className="flex flex-wrap gap-2 text-xs">
            {[
              ["metro:12420", "Austin, TX"],
              ["county:02020", "Anchorage, AK"],
              ["county:15003", "Honolulu, HI"],
              ["county:36061", "New York (Manhattan), NY"],
              ["state:48", "Texas"],
            ].map(([g, lbl]) => (
              <button key={g} type="button" className="btn-terminal py-1" onClick={() => sel.update({ geo: g })}>
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Rental Telemetry Cards */}
      <Async state={profile} empty="No rental metrics found for this geography.">
        {(env) => (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {RENTAL_METRICS.map((c) => {
                const o = pick(c);
                return o ? <MetricCard key={c} obs={o} name={metrics.name(c)} caveat={metrics.byCode[c]?.caveat} /> : null;
              })}
            </div>

            <section className="grid gap-3 md:grid-cols-3 text-xs">
              <div className="kpi-tile">
                <p className="kpi-label">Gross Rent (Cap-Aware)</p>
                <p className="kpi-value">
                  {formatObservationValue(rentObs?.value, rentObs?.unit, rentObs?.quality_flags, "acs_median_gross_rent")}
                </p>
                <p className="text-[11px] text-ink-2">
                  {rentObs?.quality_flags.includes("top_coded")
                    ? "Top-coded at $3,500+ (stored code 3501); excluded from distribution stats."
                    : "Includes utilities paid by renter (ACS B25064)."}
                </p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Implied Value-to-Gross-Annual-Rent</p>
                <p className="kpi-value">{priceToAnnualRent !== null ? `${priceToAnnualRent.toFixed(1)}×` : "Unavailable"}</p>
                <p className="text-[11px] text-ink-2">
                  Ratio of ACS owner estimate to 12× ACS gross rent (withheld when either median is capped).
                </p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">HUD FMR / SAFMR Program Standard</p>
                <p className="kpi-value text-base">{hudActive ? "Active" : "Pending Decision 24"}</p>
                <p className="text-[11px] text-ink-2">
                  {hudActive
                    ? "HUD Fair Market Rent loaded."
                    : "40th-percentile HUD program benchmark awaiting Decision 24 / HUD_API_TOKEN."}
                </p>
              </div>
            </section>

            <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
          </div>
        )}
      </Async>

      {/* Historical Rent Trend + Nationwide Distribution */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="panel p-3 space-y-2 min-w-0 overflow-x-hidden">
          <h2 className="panel-title">Historical Median Gross Rent Trend ({GEO_TYPE_LABEL[activeGeo.type]})</h2>
          <Async state={rentSeries} empty="No historical ACS B25064 rent series for this market.">
            {(env) => (
              <LineChart
                segments={env.data.segments}
                unit={env.data.segments[0]?.unit ?? "USD"}
                title="Median Gross Rent (ACS B25064)"
              />
            )}
          </Async>
        </section>

        <section className="panel p-3 space-y-2 min-w-0 overflow-x-hidden">
          <h2 className="panel-title">Nationwide Distribution of Median Gross Rent ({GEO_TYPE_LABEL[rankGeo]})</h2>
          <ServerDistributionPanel
            metric="acs_median_gross_rent"
            category=""
            label="Median Gross Rent"
            unit="USD"
            geoType={rankGeo}
            state={rankGeo === "county" && /^\d{2}$/.test(stateFilter) ? stateFilter : null}
            reliability="exclude_unreliable"
            fallbackRows={[]}
            names={new Map()}
          />
        </section>
      </div>

      {/* Cross-Market Rent Rankings */}
      <section className="panel overflow-hidden" aria-label="Gross rent rankings">
        <div className="panel-header">
          <h2 className="panel-title">Cross-Market Gross Rent Rankings (Cap-Code Aware)</h2>
          <div className="flex flex-wrap gap-2 text-xs min-w-0">
            <select className="control-input py-1 max-w-full min-w-0" aria-label="Ranking geography" value={rankGeo} onChange={(e) => setRankGeo(e.target.value as typeof rankGeo)}>
              <option value="metro">Metros</option>
              <option value="county">Counties</option>
              <option value="state">States</option>
            </select>
            {rankGeo === "county" && (
              <input
                type="text"
                maxLength={2}
                placeholder="State FIPS"
                aria-label="Filter county rankings by state FIPS"
                className="control-input py-1 w-24 tabular max-w-full"
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value.replace(/[^\d]/g, ""))}
              />
            )}
            <select className="control-input py-1 max-w-full min-w-0" aria-label="Sort order" value={rankOrder} onChange={(e) => setRankOrder(e.target.value as typeof rankOrder)}>
              <option value="desc">Highest rent first</option>
              <option value="asc">Lowest rent first</option>
            </select>
          </div>
        </div>
        <Async state={rankings}>
          {(env) => (
            <VirtualTable
              rows={env.data.rows}
              rowKey={(r) => r.geo_id}
              maxHeight={380}
              columns={[
                { key: "rank", header: "Rank", className: "num", render: (r) => r.rank },
                {
                  key: "name",
                  header: "Market",
                  render: (r) => (
                    <Link href={sel.href("/rentals/", { geo: `${env.data.geo_type}:${r.geo_id}` })} className="text-accent underline">
                      {r.name ?? r.geo_id}
                    </Link>
                  ),
                },
                {
                  key: "val",
                  header: "Median Gross Rent",
                  className: "num",
                  render: (r) => formatObservationValue(r.value, r.unit, r.quality_flags, "acs_median_gross_rent"),
                },
                { key: "moe", header: "MOE (90%)", className: "num", render: (r) => formatMoe(r.moe, r.unit) ?? "—" },
                { key: "rel", header: "Reliability", render: (r) => <ReliabilityBadge grade={r.reliability} /> },
              ]}
            />
          )}
        </Async>
      </section>

      {/* Rent vs. Buy Explicit Assumption Reminder */}
      <section className="panel p-4 text-xs space-y-1.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="panel-title">Rent vs. Buy Horizon Analysis</h2>
          <Link href={sel.href("/scenarios/", { calc: "rent-vs-buy", geo: geoKey(activeGeo) })} className="text-accent underline">
            Launch Rent vs. Buy with Explicit User Assumptions →
          </Link>
        </div>
        <p className="text-ink-2">
          For reference only: current market median gross rent is{" "}
          <strong>{formatObservationValue(rentObs?.value, rentObs?.unit, rentObs?.quality_flags, "acs_median_gross_rent")}</strong>
          {burdenObs?.value !== null && burdenObs?.value !== undefined && ` (${formatValue(burdenObs.value, "percent")} renter cost-burdened)`}
          {incomeObs?.value !== null && incomeObs?.value !== undefined && ` · median household income ${formatObservationValue(incomeObs.value, incomeObs.unit, incomeObs.quality_flags, "acs_median_household_income")}`}.
          The Rent vs. Buy calculator intentionally requires you to enter your property-specific monthly rent, appreciation, rent growth, and
          investment return rather than substituting an area median.
        </p>
      </section>
    </div>
  );
}
