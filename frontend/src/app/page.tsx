"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoIndicesPanel } from "@/components/GeoIndicesPanel";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { ReliabilityBadge } from "@/components/MetricCard";
import { Notice } from "@/components/QualityNotice";
import { formatDate, formatGrowth, formatMoe, formatObservationValue, formatValue, GEO_TYPE_LABEL, productName, reliabilityOf, sourceName } from "@/lib/format";
import { summarizeReleases } from "@/lib/releases";
import { geoKey, useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Coverage, Envelope, FreshnessData, GeographyDetail, Health, Observation, Profile, Rankings, Release, Series, Signals } from "@/types/api";

const START = [
  ["metro:12420", "Austin metro"],
  ["county:48453", "Travis County, TX"],
  ["state:48", "Texas"],
  ["nation:1", "United States"],
] as const;

function MortgageCoverage({ snapshot }: { snapshot: string }) {
  const params = { metric: "hmda_purchase_originations", snapshot_id: snapshot };
  const counties = useApi<Envelope<Coverage>>(apiUrl("/coverage", { ...params, geo_type: "county" }));
  const metros = useApi<Envelope<Coverage>>(apiUrl("/coverage", { ...params, geo_type: "metro" }));

  return (
    <Notice title="Mortgage (HMDA) coverage">
      <Async state={counties}>
        {({ data: county }) => (
          <Async state={metros}>
            {({ data: metro }) => {
              const countyCounts = new Map(county.releases.map((r) => [r.release_id, r.available]));
              const metroCounts = new Map(metro.releases.map((r) => [r.release_id, r.available]));
              const releases = Array.from(new Set([...countyCounts.keys(), ...metroCounts.keys()])).sort().reverse();
              if (!releases.length) return <p>This snapshot contains no purchase-loan aggregates.</p>;

              return (
                <>
                  <div className="overflow-x-auto">
                    <table className="data">
                      <caption className="text-left">Markets with published purchase-loan counts</caption>
                      <thead>
                        <tr><th scope="col">Release</th><th scope="col" className="num">Counties</th><th scope="col" className="num">Metros</th></tr>
                      </thead>
                      <tbody>
                        {releases.map((release) => (
                          <tr key={release}>
                            <th scope="row" className="wrap-anywhere">{release}</th>
                            <td className="num">{(countyCounts.get(release) ?? 0).toLocaleString()}</td>
                            <td className="num">{(metroCounts.get(release) ?? 0).toLocaleString()}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="mt-2">Coverage varies by release. A missing market has no published count in that release. Cash purchases are outside HMDA coverage.</p>
                </>
              );
            }}
          </Async>
        )}
      </Async>
    </Notice>
  );
}

type ScreenerKey = "demand" | "migration" | "origination_growth" | "permits" | "affordability";

const SCREENERS: Record<ScreenerKey, { label: string; metric: string; order: "desc" | "asc"; note: string }> = {
  demand: {
    label: "Demand pressure",
    metric: "demand_pressure",
    order: "desc",
    note: "Household growth minus housing-unit growth (percentage points). Positive values indicate household formation outpacing unit growth.",
  },
  migration: {
    label: "Net filer migration",
    metric: "irs_net_migration_rate_filer",
    order: "desc",
    note: "IRS SOI net filer migration rate per 100 matched returns (tax-filer universe).",
  },
  origination_growth: {
    label: "Purchase loan growth",
    metric: "hmda_purchase_origination_growth",
    order: "desc",
    note: "Year-over-year change in HMDA home-purchase mortgage originations.",
  },
  permits: {
    label: "Permitted units (BPS)",
    metric: "bps_units_total",
    order: "desc",
    note: "Annual housing units authorized by Census Building Permits Survey (requires TRANSFORM_VERSION=3 snapshot).",
  },
  affordability: {
    label: "Lowest price-to-income",
    metric: "acs_price_to_income",
    order: "asc",
    note: "Ratio of ACS median owner-occupied home value to median household income.",
  },
};

type TrendKey = "fhfa_hpi_po_sa|quarterly" | "pmms_30yr_fixed_rate|weekly" | "pep_population|" | "acs_median_home_value|" | "irs_net_migration_rate_filer|";

const OVERVIEW_TRENDS: { key: TrendKey; label: string; metric: string; category: string; nationalOnly?: boolean }[] = [
  { key: "fhfa_hpi_po_sa|quarterly", label: "FHFA HPI (PO SA)", metric: "fhfa_hpi_po_sa", category: "quarterly" },
  { key: "pmms_30yr_fixed_rate|weekly", label: "30Y Mortgage Rate (PMMS)", metric: "pmms_30yr_fixed_rate", category: "weekly", nationalOnly: true },
  { key: "pep_population|", label: "Population (PEP)", metric: "pep_population", category: "" },
  { key: "acs_median_home_value|", label: "Median Home Value", metric: "acs_median_home_value", category: "" },
  { key: "irs_net_migration_rate_filer|", label: "IRS Net Migration", metric: "irs_net_migration_rate_filer", category: "" },
];

function PillarRow({ label, obs, extra }: { label: string; obs?: Observation; extra?: string | null }) {
  const [inspect, setInspect] = useState(false);
  // Several sources (BPS permits, IRS county flows, HMDA growth) are not published at the national level.
  const geo = useSelection().geo;
  const national = !geo || geo.type === "nation";
  return (
    <div className="border-b border-line/60 py-1.5 last:border-b-0">
      <div className="flex items-baseline justify-between gap-2">
        <div className="min-w-0">
          {obs ? (
            <button
              type="button"
              className="text-left text-xs text-ink-2 hover:text-accent underline decoration-line underline-offset-2"
              aria-expanded={inspect}
              onClick={() => setInspect((v) => !v)}
              title="Inspect underlying release & provenance"
            >
              {label}
            </button>
          ) : (
            <span className="text-xs text-ink-2">{label}</span>
          )}
          {obs && (
            <span className="ml-1.5 text-[10px] text-ink-2">
              ({obs.period_label} · {productName(obs.product)})
            </span>
          )}
        </div>
        <div className={`${obs ? "shrink-0" : "min-w-0"} text-right`}>
          <span
            className={`text-sm font-semibold tabular ${obs?.value === null || obs === undefined ? "text-na" : "text-ink"}`}
            title={obs ? undefined : "No observation for this geography in the snapshot. Some sources are published only for counties or metro areas; select one to localize."}
          >
            {obs ? formatObservationValue(obs.value, obs.unit, obs.quality_flags, obs.metric_code) : national ? "County/metro only" : "Unavailable"}
          </span>
          {obs?.moe != null && (
            <span className="ml-1 text-[10px] text-ink-2 tabular">{formatMoe(obs.moe, obs.unit)}</span>
          )}
          {extra && <span className="ml-1.5 text-[11px] text-ink-2 tabular">{extra}</span>}
        </div>
      </div>
      {inspect && obs && (
        <div className="mt-1 rounded border border-line bg-surface-2 px-2 py-1 text-[10px] text-ink-2">
          <code>{obs.metric_code}</code> · release <code>{obs.release_id}</code> · {sourceName(obs.source_id)} · avail.{" "}
          {formatDate(obs.available_from)}
          {obs.missing_reason && ` · missing: ${obs.missing_reason}`}
        </div>
      )}
    </div>
  );
}

export default function OverviewPage() {
  const sel = useSelection();
  const router = useRouter();
  const metrics = useMetrics();
  const [screener, setScreener] = useState<ScreenerKey>("demand");
  const [trendKey, setTrendKey] = useState<TrendKey>("fhfa_hpi_po_sa|quarterly");

  const activeGeo = sel.geo ?? { type: "nation" as const, id: "1" };
  const activeKey = geoKey(activeGeo);

  const health = useApi<Health>(apiUrl("/health"));
  const sid = sel.snapshot ?? health.data?.current_snapshot ?? null;
  const rels = useApi<{ data: Release[] }>(sid ? apiUrl(`/snapshots/${sid}/releases`) : null);
  const freshness = useApi<Envelope<FreshnessData>>(apiUrl("/data/freshness", { snapshot_id: sel.snapshot }));
  const geoDetail = useApi<Envelope<GeographyDetail>>(apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}`, { snapshot_id: sel.snapshot }));
  const profile = useApi<Envelope<Profile>>(apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}/profile`, sel.apiParams));
  const nationProfile = useApi<Envelope<Profile>>(
    activeGeo.type === "nation" && activeGeo.id === "1" ? null : apiUrl("/geographies/nation/1/profile", sel.apiParams),
  );
  const signals = useApi<Envelope<Signals>>(apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}/signals`, sel.apiParams));

  const trendOpt = OVERVIEW_TRENDS.find((t) => t.key === trendKey) ?? OVERVIEW_TRENDS[0];
  const trendGeo = trendOpt.nationalOnly ? { type: "nation" as const, id: "1" } : activeGeo;
  const trendSeries = useApi<Envelope<Series>>(
    apiUrl(`/geographies/${trendGeo.type}/${trendGeo.id}/series`, { metric: trendOpt.metric, category: trendOpt.category, ...sel.apiParams }),
  );

  const sc = SCREENERS[screener];
  const oppRankings = useApi<Envelope<Rankings>>(
    apiUrl("/rankings", { metric: sc.metric, geo_type: "metro", order: sc.order, limit: 8, ...sel.apiParams }),
  );

  const activeName = geoDetail.data?.data.vintages[0]?.name ?? (activeGeo.type === "nation" ? "United States" : activeGeo.id);
  const allObs = profile.data ? Object.values(profile.data.data).flat() : [];
  const nationObs = activeGeo.type === "nation" ? allObs : nationProfile.data ? Object.values(nationProfile.data.data).flat() : [];
  const hasAcs1 = allObs.some((o) => o.product === "acs1");
  const acsProduct = hasAcs1 ? "acs1" : "acs5";
  const pick = (code: string, category = "") =>
    allObs.find((o) => o.metric_code === code && o.category === category && (o.source_id !== "acs" || o.product === acsProduct));
  const pickNation = (code: string, category = "") =>
    nationObs.find((o) => o.metric_code === code && o.category === category);

  const hpiMomentum = signals.data?.data.home_price_momentum;
  const laborUnemp = pick("bls_unemployment_rate", "monthly") ?? pick("bls_unemployment_rate", "") ?? pick("acs_unemployment_rate");
  const pmms30 = pickNation("pmms_30yr_fixed_rate", "weekly") ?? pickNation("pmms_30yr_fixed_rate", "");
  const pmms15 = pickNation("pmms_15yr_fixed_rate", "weekly") ?? pickNation("pmms_15yr_fixed_rate", "");

  return (
    <div className="space-y-6">
      {/* Terminal Command Header */}
      <section className="panel p-4">
        <div className="grid gap-4 lg:grid-cols-[1.25fr_1fr] lg:items-center">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-accent">
              <span>Institutional Market Intelligence</span>
              <span className="text-ink-2">·</span>
              <span className="text-ink-2">Public-Data Research Command Center</span>
            </div>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
              U.S. Residential Buyers &amp; Sellers Intelligence
            </h1>
            <p className="mt-1.5 max-w-2xl text-xs leading-relaxed text-ink-2">
              Source-attributed demand, turnover, liquidity, affordability, housing supply, labor, mortgage rates, and migration signals across U.S.
              states, metros, counties, and school districts. Click any indicator label to inspect its exact release and source provenance.
            </p>
          </div>
          <div className="rounded border border-line bg-surface-2 p-3">
            <GeoSearch
              snapshot={sel.snapshot}
              onSelect={(h) => router.push(sel.href("/explore/", { geo: `${h.geo_type}:${h.geo_id}` }))}
            />
            <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
              <span className="text-ink-2">Quick benchmarks:</span>
              {START.map(([g, label]) => (
                <Link key={g} href={sel.href("/explore/", { geo: g })} className="text-accent underline underline-offset-2">
                  {label}
                </Link>
              ))}
            </div>
          </div>
        </div>
      </section>

      {health.data && health.data.data_status !== "ready" && (
        <Notice kind="error" title={`Data status: ${health.data.data_status}`}>
          {health.data.data_status === "no_snapshot"
            ? "No data snapshot yet. Run `uv run python scripts/ingest.py` then `uv run python -m pipelines.build`."
            : health.data.data_status === "not_built"
              ? "The current snapshot is not built. Run `uv run python -m pipelines.build`."
              : `The processed snapshot could not be read (${health.data.detail ?? "unknown error"}).`}
        </Notice>
      )}
      {health.error && <Notice kind="error" title="API not reachable">{health.error.message}</Notice>}

      {/* Analytical Pillars for Active / Benchmark Market */}
      <section aria-labelledby="market-pillars-heading" className="space-y-3">
        <div className="section-heading">
          <div>
            <h2 id="market-pillars-heading">
              Market Telemetry: {activeName}{" "}
              <span className="text-xs font-normal normal-case tracking-normal text-ink-2">
                ({GEO_TYPE_LABEL[activeGeo.type]} · {sel.geo ? "Selected market" : "National baseline — select a market to localize"})
              </span>
            </h2>
          </div>
          <div className="flex flex-wrap gap-3 text-xs">
            <Link href={sel.href("/coverage/")}>50-state coverage →</Link>
            <Link href={sel.href("/explore/", { geo: activeKey })}>Open full profile →</Link>
            <Link href={sel.href("/map/")}>Spatial heatmap →</Link>
            <Link href={sel.href("/rentals/", { geo: activeKey })}>Rental intelligence →</Link>
            <Link href={sel.href("/indices/")}>Experimental indices →</Link>
            <Link href={sel.href("/scenarios/", { geo: activeKey })}>Affordability stress test →</Link>
          </div>
        </div>

        <Async state={profile} empty="No telemetry observations available for this geography.">
          {() => (
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {/* 1. Buyer Demand & Migration */}
              <article className="panel" aria-label="Buyer demand">
                <div className="panel-header">
                  <h3 className="panel-title text-accent">1. Buyer Demand &amp; Migration</h3>
                  <Link href={sel.href("/explore/", { geo: activeKey, tab: "buyers" })} className="text-[11px] text-accent underline">
                    Buyers workflow
                  </Link>
                </div>
                <div className="p-3">
                  <PillarRow label="Demand pressure (HH vs unit growth)" obs={pick("demand_pressure")} />
                  <PillarRow label="Household growth rate" obs={pick("household_growth_rate")} />
                  <PillarRow label="HMDA purchase originations" obs={pick("hmda_purchase_originations")} />
                  <PillarRow label="HMDA origination growth" obs={pick("hmda_purchase_origination_growth")} />
                  <PillarRow label="IRS net filer migration rate" obs={pick("irs_net_migration_rate_filer")} />
                  <PillarRow label="PEP net migration (residents)" obs={pick("pep_net_migration")} />
                </div>
              </article>

              {/* 2. Seller Pressure & Supply */}
              <article className="panel" aria-label="Seller pressure">
                <div className="panel-header">
                  <h3 className="panel-title text-series-2">2. Seller Pressure &amp; Supply</h3>
                  <Link href={sel.href("/explore/", { geo: activeKey, tab: "homeowners" })} className="text-[11px] text-accent underline">
                    Sellers workflow
                  </Link>
                </div>
                <div className="p-3">
                  <PillarRow label="Moved in past year (turnover)" obs={pick("acs_moved_past_year_rate")} />
                  <PillarRow label="Homeownership rate" obs={pick("acs_homeownership_rate")} />
                  <PillarRow label="Housing units permitted (BPS)" obs={pick("bps_units_total")} />
                  <PillarRow label="Single-family permits (BPS)" obs={pick("bps_units_single_family")} />
                  <PillarRow label="Housing unit growth rate" obs={pick("housing_unit_growth_rate")} />
                  <PillarRow label="HMDA owner-occupied loan share" obs={pick("hmda_owner_occupied_share")} />
                </div>
              </article>

              {/* 3. Market Liquidity & Balance */}
              <article className="panel" aria-label="Market liquidity">
                <div className="panel-header">
                  <h3 className="panel-title text-good">3. Market Liquidity &amp; Imbalance</h3>
                  <Link href={sel.href("/explore/", { geo: activeKey, tab: "housing" })} className="text-[11px] text-accent underline">
                    Housing tab
                  </Link>
                </div>
                <div className="p-3">
                  <PillarRow label="Vacancy rate (gross)" obs={pick("acs_vacancy_rate")} />
                  <PillarRow label="Total housing units" obs={pick("acs_housing_units")} />
                  <PillarRow label="Owner-occupied housing units" obs={pick("acs_owner_occupied_units")} />
                  <PillarRow label="Median purchase loan amount" obs={pick("hmda_median_loan_amount")} />
                  <PillarRow label="5+ unit multifamily permits (BPS)" obs={pick("bps_units_multifamily_5plus")} />
                  <PillarRow label="Moved from different state" obs={pick("acs_moved_from_different_state_rate")} />
                </div>
              </article>

              {/* 4. Housing Affordability & Mortgage Rates */}
              <article className="panel" aria-label="Housing affordability">
                <div className="panel-header">
                  <h3 className="panel-title text-warn">4. Affordability &amp; Mortgage Rates</h3>
                  <Link href={sel.href("/scenarios/", { geo: activeKey, ...(pmms30?.value ? { rate_pct: String(pmms30.value) } : {}) })} className="text-[11px] text-accent underline">
                    Stress test
                  </Link>
                </div>
                <div className="p-3">
                  <PillarRow label="Price-to-income ratio" obs={pick("acs_price_to_income")} />
                  <PillarRow label="Median home value" obs={pick("acs_median_home_value")} />
                  <PillarRow label="Median household income" obs={pick("acs_median_household_income")} />
                  <PillarRow label="Owner cost-burdened share" obs={pick("acs_owner_cost_burden_share")} />
                  <PillarRow label="U.S. 30Y fixed rate (PMMS)" obs={pmms30} />
                  <PillarRow label="U.S. 15Y fixed rate (PMMS)" obs={pmms15} />
                </div>
              </article>

              {/* 5. Market Risk, Employment & Signals */}
              <article className="panel md:col-span-2 xl:col-span-2" aria-label="Market risk">
                <div className="panel-header">
                  <h3 className="panel-title text-critical">5. Market Risk, Employment &amp; Emerging Signals</h3>
                  <Link href={sel.href("/explore/", { geo: activeKey, tab: "signals" })} className="text-[11px] text-accent underline">
                    All signals &amp; tests
                  </Link>
                </div>
                <div className="grid gap-4 p-3 sm:grid-cols-2">
                  <div>
                    <div className="flex items-baseline justify-between border-b border-line/60 py-1.5">
                      <span className="text-xs text-ink-2">FHFA 4-quarter HPI momentum</span>
                      <span className="text-sm font-semibold tabular">
                        {hpiMomentum ? formatGrowth(hpiMomentum.four_quarter_change) : "Unavailable"}
                      </span>
                    </div>
                    {hpiMomentum && (
                      <p className="mt-0.5 text-[11px] text-ink-2">
                        {metrics.name(hpiMomentum.metric_code)} · {hpiMomentum.compared_with} → {hpiMomentum.period_end}
                        {hpiMomentum.percentile != null && ` · ${hpiMomentum.percentile}th peer pct.`}
                      </p>
                    )}
                    <PillarRow label="Unemployment rate (LAUS / ACS)" obs={laborUnemp} />
                    <PillarRow label="Covered employment (BLS QCEW)" obs={pick("qcew_employment")} />
                    <PillarRow label="Average annual pay (BLS QCEW)" obs={pick("qcew_avg_annual_pay")} />
                  </div>
                  <div className="rounded border border-line bg-surface-2 p-2.5 text-xs space-y-2">
                    <p className="font-semibold text-ink">Emerging Signals &amp; Statistical Context</p>
                    {signals.data?.data.acs_changes?.length ? (
                      <ul className="space-y-1 text-[11px] text-ink-2">
                        {signals.data.data.acs_changes.filter((c) => c.significant_90).slice(0, 3).map((c) => (
                          <li key={`${c.metric_code}-${c.product}`} className="flex justify-between gap-2">
                            <span>
                              {metrics.name(c.metric_code)}{" "}
                              <span className="text-ink-2">({c.product === "acs1" ? "ACS 1-yr" : c.product === "acs5" ? "ACS 5-yr" : c.product})</span>
                            </span>
                            <span className="font-mono text-ink">
                              {c.percent_change !== null ? `${c.percent_change > 0 ? "+" : ""}${c.percent_change}%` : "—"} (90% sig.)
                            </span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-[11px] text-ink-2">
                        ACS estimates carry 90% margins of error; zero-valued observations are always distinguished from missing/unavailable data.
                      </p>
                    )}
                    <div className="flex flex-wrap items-center gap-2 pt-1">
                      {pick("acs_median_home_value") && (
                        <ReliabilityBadge
                          grade={reliabilityOf(
                            pick("acs_median_home_value")!.quality_flags,
                            pick("acs_median_home_value")!.value,
                            pick("acs_median_home_value")!.moe,
                          )}
                        />
                      )}
                      <Link href={sel.href("/forecasts/", { geo: activeKey })} className="text-accent underline">
                        View &lt;12m forecasts →
                      </Link>
                    </div>
                  </div>
                </div>
              </article>
            </div>
          )}
        </Async>
      </section>

      {/* Historical Trends Panel */}
      <section aria-labelledby="overview-trends-heading" className="panel p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
          <div>
            <h2 id="overview-trends-heading" className="panel-title">
              Historical Market Trajectory — {trendOpt.nationalOnly ? "United States (National Rate)" : activeName}
            </h2>
            <p className="text-[11px] text-ink-2">Segments never splice across survey products or geography boundary changes.</p>
          </div>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Historical trend series">
            {OVERVIEW_TRENDS.map((t) => (
              <button
                key={t.key}
                type="button"
                aria-pressed={trendKey === t.key}
                onClick={() => setTrendKey(t.key)}
                className={`rounded border px-2 py-1 text-xs ${
                  trendKey === t.key ? "border-ink bg-ink text-white" : "border-line bg-surface text-ink-2 hover:border-ink hover:text-ink"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
        <Async state={trendSeries} empty={`No historical series for ${trendOpt.label} in ${trendOpt.nationalOnly ? "United States" : activeName}.`}>
          {(env) => (
            <LineChart
              segments={env.data.segments}
              unit={env.data.segments[0]?.unit ?? ""}
              title={`${trendOpt.label} (${trendOpt.nationalOnly ? "United States" : activeName})`}
            />
          )}
        </Async>
      </section>

      {/* Experimental Market Indices for Active County / Metro (when backend active) */}
      {(activeGeo.type === "county" || activeGeo.type === "metro") && <GeoIndicesPanel geo={activeGeo} />}

      {/* 6. Emerging Market Opportunities Screener */}
      <section aria-labelledby="opportunities-heading" className="panel overflow-hidden">
        <div className="panel-header">
          <div>
            <h2 id="opportunities-heading" className="panel-title">
              6. Emerging Market Screening (U.S. Metros)
            </h2>
            <p className="mt-0.5 text-[11px] text-ink-2">{sc.note}</p>
          </div>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Screener indicator">
            {(Object.keys(SCREENERS) as ScreenerKey[]).map((key) => (
              <button
                key={key}
                type="button"
                aria-pressed={screener === key}
                onClick={() => setScreener(key)}
                className={`rounded border px-2 py-1 text-xs font-medium ${
                  screener === key
                    ? "border-ink bg-ink text-white"
                    : "border-line bg-surface text-ink-2 hover:border-ink hover:text-ink"
                }`}
              >
                {SCREENERS[key].label}
              </button>
            ))}
          </div>
        </div>
        <Async state={oppRankings} empty="No metro rankings available for this indicator and date.">
          {(env) => (
            <div>
              <div className="overflow-x-auto">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col" className="num">Rank</th>
                      <th scope="col">Metro Area (CBSA)</th>
                      <th scope="col">Period</th>
                      <th scope="col" className="num">Value</th>
                      <th scope="col" className="num">MOE (90%)</th>
                      <th scope="col" className="num">Percentile</th>
                      <th scope="col">Reliability</th>
                      <th scope="col">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {env.data.rows.map((row) => (
                      <tr key={row.geo_id}>
                        <td className="num font-mono">{row.rank}</td>
                        <td>
                          <Link className="font-medium text-accent underline" href={sel.href("/explore/", { geo: `metro:${row.geo_id}` })}>
                            {row.name ?? row.geo_id}
                          </Link>
                          <span className="ml-1.5 font-mono text-[11px] text-ink-2">{row.geo_id}</span>
                        </td>
                        <td>{row.period_label}</td>
                        <td className="num font-semibold">{formatValue(row.value, row.unit)}</td>
                        <td className="num text-ink-2">{formatMoe(row.moe, row.unit) ?? "—"}</td>
                        <td className="num">{row.percentile}</td>
                        <td><ReliabilityBadge grade={row.reliability} /></td>
                        <td>
                          <button
                            type="button"
                            className="text-xs text-accent underline"
                            onClick={() => sel.update({ geo: `metro:${row.geo_id}` })}
                          >
                            Focus
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line bg-surface-2 px-3 py-2 text-[11px] text-ink-2">
                <span>
                  Release <code>{env.data.release_id}</code> · {env.page?.total.toLocaleString() ?? env.data.rows.length} reliable metros ranked
                </span>
                <div className="flex gap-3">
                  <Link href={sel.href("/indices/")} className="text-accent underline">
                    Experimental composite indices →
                  </Link>
                  <Link href={sel.href("/rankings/", { rank_geo: "metro", metric: sc.metric, order: sc.order })} className="text-accent underline">
                    Open full rankings table →
                  </Link>
                </div>
              </div>
            </div>
          )}
        </Async>
      </section>

      {/* Source Freshness & Snapshot Telemetry */}
      <section aria-labelledby="dates">
        <div className="section-heading">
          <div className="flex flex-wrap items-center gap-3">
            <h2 id="dates">Source Releases &amp; Data Freshness</h2>
            {freshness.data && (
              <span className="text-xs text-ink-2">
                Freshness policy ({freshness.data.data.checked_on}):{" "}
                <strong className="text-good">{freshness.data.data.summary.fresh} fresh</strong>
                {freshness.data.data.summary.stale_period > 0 && (
                  <span className="ml-1 text-warn">· {freshness.data.data.summary.stale_period} stale period</span>
                )}
                {freshness.data.data.summary.missing > 0 && (
                  <span className="ml-1 text-ink-2">· {freshness.data.data.summary.missing} gated/missing</span>
                )}
              </span>
            )}
          </div>
          <Link href={sel.href("/data/")}>Data registry &amp; methods →</Link>
        </div>
        {health.loading && !sid && <p role="status" className="text-xs text-ink-2">Loading snapshot…</p>}
        <Async state={rels}>
          {(d) => {
            const sources = summarizeReleases(d.data);
            const maxCount = Math.max(1, ...sources.map((s) => s.releases));
            if (!sources.length) return <Notice title="No releases in this snapshot" />;
            const freshBySource = new Map((freshness.data?.data.sources ?? []).map((f) => [f.source_id, f]));
            return (
              <>
                <dl className="snapshot-totals" aria-label="Snapshot release summary">
                  <div>
                    <dt>Sources</dt>
                    <dd>{sources.length.toLocaleString()}</dd>
                  </div>
                  <div>
                    <dt>Releases</dt>
                    <dd>{d.data.length.toLocaleString()}</dd>
                  </div>
                  <div>
                    <dt>Latest available release</dt>
                    <dd>{formatDate(sources.map((s) => s.latestAvailable).filter((date) => date !== null).sort().at(-1) ?? null)}</dd>
                  </div>
                </dl>
                <ul className="source-grid" data-testid="data-dates">
                  {sources.map((s) => {
                    const fr = freshBySource.get(s.source);
                    return (
                      <li key={s.source}>
                        <div className="flex items-start justify-between gap-1">
                          <h3 className="min-w-0 break-words">{sourceName(s.source)}</h3>
                          {fr && (
                            <span
                              className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                                fr.status === "fresh"
                                  ? "bg-good-soft text-good"
                                  : fr.status === "missing"
                                    ? "bg-surface-2 text-ink-2"
                                    : "bg-warn-soft text-warn"
                              }`}
                            >
                              {fr.status.replaceAll("_", " ")}
                            </span>
                          )}
                        </div>
                        <p className="release-date">{formatDate(s.latestAvailable)}</p>
                        <p className="text-[11px] text-ink-2">Latest available release</p>
                        <div className="release-track" aria-hidden="true">
                          <span style={{ width: `${(100 * s.releases) / maxCount}%` }} />
                        </div>
                        <p className="text-[11px] text-ink-2">
                          <strong className="text-ink">{s.releases} {s.releases === 1 ? "release" : "releases"}</strong> · retrieved{" "}
                          {formatDate(s.latestRetrieved)}
                        </p>
                        {s.unknownDates > 0 && <p className="text-[11px] text-ink-2">{s.unknownDates} with unknown publication date</p>}
                      </li>
                    );
                  })}
                </ul>
              </>
            );
          }}
        </Async>
      </section>

      <section aria-labelledby="coverage">
        <h2 id="coverage" className="mb-2 text-sm font-bold uppercase tracking-wider text-ink">
          Coverage &amp; Methodological Guardrails
        </h2>
        <div className="grid gap-3 lg:grid-cols-2">
          {(sel.snapshot || health.data?.data_status === "ready") && sid && <MortgageCoverage snapshot={sid} />}
          <Notice kind="info" title="ACS 1-year vs 5-year">
            ACS 1-year covers areas of 65,000+ people; smaller counties and districts use 5-year estimates. The two are never mixed in one
            comparison or trend line.
          </Notice>
          <Notice kind="info" title="Migration universes">
            IRS migration counts tax filers, Population Estimates count residents, and ACS measures movers. They are shown side by side, not combined.
          </Notice>
          <Notice kind="experimental" title="Forecasts">
            Population growth and property-value change (1–3 quarters, under 12 months) are experimental. None is approved for decisions.{" "}
            <Link className="text-accent underline" href={sel.href("/forecasts/")}>
              See validation
            </Link>
            .
          </Notice>
        </div>
      </section>
    </div>
  );
}
