"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoIndicesPanel } from "@/components/GeoIndicesPanel";
import { GeoSearch } from "@/components/GeoSearch";
import { HistoryChart } from "@/components/HistoryChart";
import { EvidenceBadge, KpiCard, MetricRow, Tip, type KpiSpec } from "@/components/Intel";
import { ReliabilityBadge } from "@/components/MetricCard";
import { Notice } from "@/components/QualityNotice";
import { formatDate, formatGrowth, formatMoe, formatSignedPercent, formatValue, GEO_TYPE_LABEL, productName, sourceName } from "@/lib/format";
import { summarizeReleases } from "@/lib/releases";
import { geoKey, useSelection, type GeoRef } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Coverage, Envelope, FreshnessData, GeographyDetail, Health, Observation, Profile, Rankings, Release, Series, Signals } from "@/types/api";

const NATION: GeoRef = { type: "nation", id: "1" };

const BENCHMARKS = [
  ["nation:1", "United States"],
  ["state:48", "Texas"],
  ["metro:12420", "Austin metro"],
  ["county:48453", "Travis County, TX"],
] as const;

/** One numbered homepage section with a consistent header. */
function Section({ n, id, title, note, links, children }: { n: number; id: string; title: string; note?: ReactNode; links?: ReactNode; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="home-section">
      <header>
        <div>
          <h2 id={id}>
            <span className="sec-no" aria-hidden="true">
              {String(n).padStart(2, "0")}
            </span>
            {title}
          </h2>
          {note && <p>{note}</p>}
        </div>
        {links && <nav className="sec-links" aria-label={`${title} links`}>{links}</nav>}
      </header>
      {children}
    </section>
  );
}

function MortgageCoverage({ snapshot }: { snapshot: string }) {
  const params = { metric: "hmda_purchase_originations", snapshot_id: snapshot };
  const counties = useApi<Envelope<Coverage>>(apiUrl("/coverage", { ...params, geo_type: "county" }));
  const metros = useApi<Envelope<Coverage>>(apiUrl("/coverage", { ...params, geo_type: "metro" }));
  return (
    <div>
      <h3 className="kpi-label mb-1">Mortgage (HMDA) coverage by release</h3>
      <Async state={counties}>
        {({ data: county }) => (
          <Async state={metros}>
            {({ data: metro }) => {
              const countyCounts = new Map(county.releases.map((r) => [r.release_id, r.available]));
              const metroCounts = new Map(metro.releases.map((r) => [r.release_id, r.available]));
              const releases = Array.from(new Set([...countyCounts.keys(), ...metroCounts.keys()])).sort().reverse();
              if (!releases.length) return <p className="text-xs text-ink-2">This snapshot contains no purchase-loan aggregates.</p>;
              return (
                <>
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Release</th>
                        <th scope="col" className="num">Counties</th>
                        <th scope="col" className="num">Metros</th>
                      </tr>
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
                  <p className="mt-1 text-[11px] text-ink-2">Markets with a published purchase-loan count. Cash purchases are outside HMDA.</p>
                </>
              );
            }}
          </Async>
        )}
      </Async>
    </div>
  );
}

const SCREENERS = {
  demand: { label: "Household vs unit growth gap", metric: "demand_pressure", order: "desc" },
  migration: { label: "Net filer migration", metric: "irs_net_migration_rate_filer", order: "desc" },
  origination_growth: { label: "Purchase-loan growth", metric: "hmda_purchase_origination_growth", order: "desc" },
  permits: { label: "Permitted units", metric: "bps_units_total", order: "desc" },
  affordability: { label: "Lowest price-to-income", metric: "acs_price_to_income", order: "asc" },
} as const;
type ScreenerKey = keyof typeof SCREENERS;

const TRENDS = [
  // spread: a cross-sectionally comparable metric for the state table (index levels and counts are not comparable across states).
  { key: "hpi", label: "FHFA HPI", metric: "fhfa_hpi_po_sa", category: "quarterly", spread: "acs_median_home_value" },
  { key: "pmms", label: "30Y mortgage rate", metric: "pmms_30yr_fixed_rate", category: "", nationalOnly: true, spread: "acs_price_to_income" },
  { key: "value", label: "Median home value (ACS)", metric: "acs_median_home_value", category: "", spread: "acs_median_home_value" },
  { key: "pop", label: "Population (PEP)", metric: "pep_population", category: "", spread: "pep_population_growth_rate" },
  { key: "mig", label: "Net migration (PEP)", metric: "pep_net_migration", category: "", spread: "irs_net_migration_rate_filer" },
  { key: "starts", label: "Housing starts", metric: "census_housing_starts", category: "", nationalOnly: true, spread: "housing_unit_growth_rate" },
] as const;
type TrendKey = (typeof TRENDS)[number]["key"];

/** States ranked on one metric: the geographic spread behind the national figure. */
function StateSpread({ metric, category, apiParams, href }: { metric: string; category: string; apiParams: Record<string, string | null | undefined>; href: (p: string, q?: Record<string, string | null>) => string }) {
  const metrics = useMetrics();
  const top = useApi<Envelope<Rankings>>(apiUrl("/rankings", { metric, category, geo_type: "state", order: "desc", limit: 5, ...apiParams }));
  const bottom = useApi<Envelope<Rankings>>(apiUrl("/rankings", { metric, category, geo_type: "state", order: "asc", limit: 5, ...apiParams }));
  return (
    <div>
      <h3 className="kpi-label mb-1">
        States by {metrics.name(metric).toLowerCase()} <EvidenceBadge code={metric} />
      </h3>
      <Async state={top} empty="This metric is not published for states in this snapshot.">
        {(t) => (
          <Async state={bottom}>
            {(b) => (
              <>
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Highest</th>
                      <th scope="col" className="num">Value</th>
                      <th scope="col">Lowest</th>
                      <th scope="col" className="num">Value</th>
                    </tr>
                  </thead>
                  <tbody>
                    {t.data.rows.map((r, i) => {
                      const lo = b.data.rows[i];
                      return (
                        <tr key={r.geo_id}>
                          <td>
                            <Link className="underline" href={href("/", { geo: `state:${r.geo_id}` })}>
                              {r.name ?? r.geo_id}
                            </Link>
                          </td>
                          <td className="num">{formatValue(r.value, r.unit)}</td>
                          <td>
                            {lo && (
                              <Link className="underline" href={href("/", { geo: `state:${lo.geo_id}` })}>
                                {lo.name ?? lo.geo_id}
                              </Link>
                            )}
                          </td>
                          <td className="num">{lo ? formatValue(lo.value, lo.unit) : ""}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                <p className="mt-1 text-[11px] text-ink-2">
                  {t.data.rows[0]?.period_label} · {t.page?.total ?? "…"} states with reliable estimates
                  {t.data.excluded_unreliable > 0 && ` · ${t.data.excluded_unreliable} excluded as unreliable`} ·{" "}
                  <Link className="underline" href={href("/map/", { metric })}>
                    Open map
                  </Link>
                </p>
              </>
            )}
          </Async>
        )}
      </Async>
    </div>
  );
}

export default function OverviewPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const [screener, setScreener] = useState<ScreenerKey>("demand");
  const [trendKey, setTrendKey] = useState<TrendKey>("hpi");

  const geo: GeoRef = sel.geo ?? NATION;
  const key = geoKey(geo);
  const national = geo.type === "nation";

  const health = useApi<Health>(apiUrl("/health"));
  const sid = sel.snapshot ?? health.data?.current_snapshot ?? null;
  const rels = useApi<{ data: Release[] }>(sid ? apiUrl(`/snapshots/${sid}/releases`) : null);
  const freshness = useApi<Envelope<FreshnessData>>(apiUrl("/data/freshness", { snapshot_id: sel.snapshot }));
  const detail = useApi<Envelope<GeographyDetail>>(apiUrl(`/geographies/${geo.type}/${geo.id}`, { snapshot_id: sel.snapshot }));
  const profile = useApi<Envelope<Profile>>(apiUrl(`/geographies/${geo.type}/${geo.id}/profile`, sel.apiParams));
  const nationProfile = useApi<Envelope<Profile>>(national ? null : apiUrl("/geographies/nation/1/profile", sel.apiParams));
  const signals = useApi<Envelope<Signals>>(apiUrl(`/geographies/${geo.type}/${geo.id}/signals`, sel.apiParams));

  const trend = TRENDS.find((t) => t.key === trendKey) ?? TRENDS[0];
  const trendGeo = "nationalOnly" in trend && trend.nationalOnly ? NATION : geo;
  const trendSeries = useApi<Envelope<Series>>(
    apiUrl(`/geographies/${trendGeo.type}/${trendGeo.id}/series`, { metric: trend.metric, category: trend.category, ...sel.apiParams }),
  );
  const sc = SCREENERS[screener];
  const ranked = useApi<Envelope<Rankings>>(apiUrl("/rankings", { metric: sc.metric, geo_type: "metro", order: sc.order, limit: 8, ...sel.apiParams }));

  const name = detail.data?.data.vintages[0]?.name ?? (national ? "United States" : geo.id);
  const all = profile.data ? Object.values(profile.data.data).flat() : [];
  const nationObs = national ? all : nationProfile.data ? Object.values(nationProfile.data.data).flat() : [];
  const acsProduct = all.some((o) => o.product === "acs1") ? "acs1" : "acs5";
  const pick = (code: string, category = ""): Observation | undefined =>
    all.find((o) => o.metric_code === code && o.category === category && (o.source_id !== "acs" || o.product === acsProduct));
  const pickUS = (code: string, category = "") => nationObs.find((o) => o.metric_code === code && o.category === category);
  const momentum = signals.data?.data.home_price_momentum;
  const sigChanges = (signals.data?.data.acs_changes ?? []).filter((c) => c.significant_90 && c.percent_change !== null);
  const unemp = pick("bls_unemployment_rate", "monthly") ?? pick("bls_unemployment_rate") ?? pick("acs_unemployment_rate");

  const KPIS: KpiSpec[] = [
    { code: "acs_median_home_value", label: "Median home value", product: acsProduct },
    { code: "acs_median_household_income", label: "Median household income", product: acsProduct },
    { code: "acs_price_to_income", label: "Price-to-income", product: acsProduct },
    { code: "fhfa_hpi_po_sa", label: "House price index", category: "quarterly", geo: national || geo.type === "state" || geo.type === "metro" ? geo : NATION },
    { code: "pmms_30yr_fixed_rate", label: "30-year mortgage rate", geo: NATION },
    { code: unemp?.metric_code === "bls_unemployment_rate" ? "bls_unemployment_rate" : "acs_unemployment_rate", label: "Unemployment rate", category: unemp?.metric_code === "bls_unemployment_rate" ? unemp.category : "", product: acsProduct },
    { code: "acs_vacancy_rate", label: "Gross vacancy", product: acsProduct },
    { code: "household_growth_rate", label: "Household growth", product: acsProduct },
    { code: "hmda_purchase_originations", label: "Financed purchases (HMDA)" },
    { code: "acs_moved_past_year_rate", label: "Residential mobility", product: acsProduct },
  ];

  const loc = (n: string) => sel.href(n, { geo: key });

  return (
    <div className="space-y-0">
      {/* 2. Market selection and data status */}
      <section aria-labelledby="home-title" className="mb-6 grid gap-4 border-b border-line pb-4 lg:grid-cols-[1fr_minmax(20rem,28rem)] lg:items-end">
        <div>
          <p className="kpi-label">U.S. residential market research · aggregate public data</p>
          <h1 id="home-title" className="mt-0.5 text-2xl text-ink">
            {name}
            <span className="ml-2 align-middle text-xs font-normal text-ink-2" style={{ fontFamily: "var(--font-sans)" }}>
              {GEO_TYPE_LABEL[geo.type]}
              {!sel.geo && " · national default"}
            </span>
          </h1>
          <p className="mt-1 max-w-3xl text-xs text-ink-2">
            Buyer demand, seller pressure, supply, affordability and risk for every U.S. state, metro and county, each figure labelled with its source,
            release date and evidence class. Not for individual targeting, lending or appraisal.
          </p>
        </div>
        <div>
          <GeoSearch snapshot={sel.snapshot} label="Select a market" onSelect={(h) => sel.update({ geo: h.geo_type === "nation" ? null : `${h.geo_type}:${h.geo_id}` })} />
          <div className="seg-toggle mt-2 flex flex-wrap gap-1.5" role="group" aria-label="Benchmark markets">
            {BENCHMARKS.map(([g, label]) => (
              <button key={g} type="button" aria-pressed={key === g} onClick={() => sel.update({ geo: g === "nation:1" ? null : g })}>
                {label}
              </button>
            ))}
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

      {/* 3. Overview */}
      <Section
        n={1}
        id="sec-overview"
        title={`Market overview: ${name}`}
        note={
          <>
            Survey figures use {productName(acsProduct)} estimates
            {acsProduct === "acs5" ? " (pooled five-year averages; small areas have no 1-year estimate)" : ""}. Snapshot built{" "}
            {formatDate(health.data?.snapshot_built_at ?? null)}; each figure carries its own release date.
          </>
        }
        links={
          <>
            <Link href={loc("/explore/")}>Full profile</Link>
            <Link href={sel.href("/compare/", { geos: key })}>Compare</Link>
            <Link href={loc("/reports/")}>Report</Link>
          </>
        }
      >
        <div className="grid gap-4 md:grid-cols-3">
          <div>
            <h3 className="kpi-label mb-1">Price momentum</h3>
            <p className="text-sm">
              {momentum && momentum.four_quarter_change !== null ? (
                <>
                  FHFA index {momentum.four_quarter_change > 0 ? "up" : momentum.four_quarter_change < 0 ? "down" : "flat"}{" "}
                  <strong className="tabular">{formatGrowth(momentum.four_quarter_change)}</strong> over four quarters to {momentum.period_end}
                  {momentum.percentile != null && ` (${momentum.percentile}th percentile of ${momentum.peers ?? "…"} ${momentum.peer_group})`}.
                </>
              ) : (
                <span className="text-ink-2">No FHFA index for this geography. FHFA covers the nation, states, the 100 largest metros and (annually) counties.</span>
              )}
            </p>
          </div>
          <div>
            <h3 className="kpi-label mb-1">Statistically significant survey changes</h3>
            {signals.loading && !signals.data ? (
              <p className="text-xs text-ink-2">Loading…</p>
            ) : sigChanges.length ? (
              <ul className="space-y-0.5 text-sm">
                {sigChanges.slice(0, 4).map((c) => (
                  <li key={`${c.metric_code}-${c.product}`} className="flex justify-between gap-2">
                    <span className="min-w-0">
                      {metrics.name(c.metric_code)} <span className="text-xs text-ink-2">({productName(c.product)})</span>
                    </span>
                    <span className="tabular">{formatSignedPercent(c.percent_change)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-ink-2">No ACS change is significant at 90% for this geography.</p>
            )}
            <p className="mt-1 text-[11px] text-ink-2">
              <Tip label={<span className="underline">What “significant” means</span>}>
                The change exceeds ACS sampling error at the 90% level. It says the estimates differ; it is not a forecast confidence and says nothing about
                future direction.
              </Tip>
            </p>
          </div>
          <div>
            <h3 className="kpi-label mb-1">Data limitations</h3>
            <ul className="list-disc space-y-0.5 pl-4 text-xs text-ink-2">
              <li>No MLS feed: days on market, price cuts and existing-home inventory are not connected (Realtor.com source is approval-gated).</li>
              <li>
                Recorded sale prices come only from public property records in the jurisdictions listed under{" "}
                <Link className="underline" href={sel.href("/transactions/")}>Recorded transactions</Link>. Elsewhere home value is the ACS owner estimate.
              </li>
              <li>HMDA counts financed purchases only; cash purchases are not included.</li>
            </ul>
          </div>
        </div>
      </Section>

      {/* 4. Primary KPIs */}
      <Section
        n={2}
        id="sec-kpis"
        title="Primary indicators"
        note="Change is against the nearest comparable period: year over year for weekly, monthly and quarterly data; non-overlapping windows for ACS 5-year. Rates change in percentage points."
      >
        <div className="kpi-grid" data-testid="kpi-grid">
          {KPIS.map((k) => (
            <KpiCard key={`${k.code}-${key}`} spec={k} geo={geo} apiParams={sel.apiParams} />
          ))}
        </div>
      </Section>

      {/* 5. Geography and history */}
      <Section
        n={3}
        id="sec-history"
        title="Geographic intelligence and historical trends"
        note="Series are never spliced across survey products or boundary changes; gaps are shown, not interpolated."
        links={
          <>
            <Link href={loc("/history/")}>Historical analysis</Link>
            <Link href={sel.href("/map/")}>Spatial heatmap</Link>
          </>
        }
      >
        <div className="grid grid-cols-[minmax(0,1fr)] gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <div className="min-w-0">
            <div className="seg-toggle mb-2 flex flex-wrap gap-1.5" role="group" aria-label="Historical series">
              {TRENDS.map((t) => (
                <button key={t.key} type="button" aria-pressed={trendKey === t.key} onClick={() => setTrendKey(t.key)}>
                  {t.label}
                  {"nationalOnly" in t && t.nationalOnly && !national ? " (U.S.)" : ""}
                </button>
              ))}
            </div>
            <Async state={trendSeries} empty={`No ${trend.label} series for ${trendGeo === NATION ? "the United States" : name}.`}>
              {(env) => <HistoryChart key={`${trend.key}-${key}`} env={env} title={`${metrics.name(trend.metric)}, ${trendGeo === NATION ? "United States" : name}`} />}
            </Async>
          </div>
          <StateSpread
            metric={trend.spread}
            category=""
            apiParams={sel.apiParams} href={sel.href} />
        </div>
      </Section>

      {/* 6. Buyers */}
      <Section
        n={4}
        id="sec-buyers"
        title="Buyer demand and migration"
        note="Indirect demand signals and financed purchase activity. None measures purchase intent; HMDA excludes cash buyers."
        links={<Link href={sel.href("/explore/", { geo: key, tab: "buyers" })}>Buyer intelligence</Link>}
      >
        <div className="grid gap-x-8 md:grid-cols-2">
          <div>
            <MetricRow code="hmda_purchase_originations" obs={pick("hmda_purchase_originations")} geo={geo} />
            <MetricRow code="hmda_purchase_origination_growth" obs={pick("hmda_purchase_origination_growth")} geo={geo} />
            <MetricRow code="hmda_median_applicant_income" obs={pick("hmda_median_applicant_income")} geo={geo} />
            <MetricRow code="household_growth_rate" obs={pick("household_growth_rate")} geo={geo} />
          </div>
          <div>
            <MetricRow code="demand_pressure" obs={pick("demand_pressure")} geo={geo} />
            <MetricRow code="irs_net_migration_rate_filer" obs={pick("irs_net_migration_rate_filer")} geo={geo} />
            <MetricRow code="pep_net_migration" obs={pick("pep_net_migration")} geo={geo} />
            <MetricRow code="acs_moved_from_different_state_rate" obs={pick("acs_moved_from_different_state_rate")} geo={geo} />
          </div>
        </div>
      </Section>

      {/* 7. Sellers */}
      <Section
        n={5}
        id="sec-sellers"
        title="Seller pressure and housing supply"
        note="Potential seller pressure and supply conditions. Mobility, cost burden and new construction are context, not confirmed selling."
        links={<Link href={sel.href("/explore/", { geo: key, tab: "homeowners" })}>Seller intelligence</Link>}
      >
        <div className="grid gap-x-8 md:grid-cols-2">
          <div>
            <MetricRow code="acs_moved_past_year_rate" obs={pick("acs_moved_past_year_rate")} geo={geo} />
            <MetricRow code="acs_owner_cost_burden_share" obs={pick("acs_owner_cost_burden_share")} geo={geo} />
            <MetricRow code="acs_homeownership_rate" obs={pick("acs_homeownership_rate")} geo={geo} />
          </div>
          <div>
            <MetricRow code="bps_units_total" obs={pick("bps_units_total")} geo={geo} />
            <MetricRow code="bps_units_single_family" obs={pick("bps_units_single_family")} geo={geo} />
            <MetricRow code="housing_unit_growth_rate" obs={pick("housing_unit_growth_rate")} geo={geo} />
          </div>
        </div>
      </Section>

      {/* 8. Liquidity */}
      <Section
        n={6}
        id="sec-liquidity"
        title="Market liquidity and imbalance"
        note="Direct liquidity measures (existing-home days on market, months' supply) need an MLS or listing source, which is not connected. The rows below are the closest public evidence, labelled by class."
        links={<Link href={sel.href("/listings/")}>Inventory &amp; listings (gated)</Link>}
      >
        <div className="grid gap-x-8 md:grid-cols-2">
          <div>
            <MetricRow code="property_turnover_rate" obs={pick("property_turnover_rate")} geo={geo} />
            <MetricRow code="uad_contract_to_appraised_ratio" obs={pick("uad_contract_to_appraised_ratio", "purchase")} geo={geo} />
            <MetricRow code="acs_homeowner_vacancy_rate" obs={pick("acs_homeowner_vacancy_rate")} geo={geo} />
            <MetricRow code="acs_vacancy_rate" obs={pick("acs_vacancy_rate")} geo={geo} />
          </div>
          <div>
            <MetricRow code="census_new_homes_months_supply" obs={pickUS("census_new_homes_months_supply")} geo={NATION} scope={national ? undefined : "U.S. value"} />
            <MetricRow code="census_new_homes_sold_saar" obs={pickUS("census_new_homes_sold_saar")} geo={NATION} scope={national ? undefined : "U.S. value"} />
            <MetricRow code="hmda_median_loan_amount" obs={pick("hmda_median_loan_amount")} geo={geo} />
          </div>
        </div>
      </Section>

      {/* 9. Affordability */}
      <Section
        n={7}
        id="sec-affordability"
        title="Affordability and mortgage rates"
        links={
          <Link href={sel.href("/scenarios/", { geo: key, ...(pickUS("pmms_30yr_fixed_rate")?.value != null ? { rate_pct: String(pickUS("pmms_30yr_fixed_rate")!.value) } : {}) })}>
            Payment scenarios
          </Link>
        }
      >
        <div className="grid gap-x-8 md:grid-cols-2">
          <div>
            <MetricRow code="acs_price_to_income" obs={pick("acs_price_to_income")} geo={geo} />
            <MetricRow code="acs_median_home_value" obs={pick("acs_median_home_value")} geo={geo} />
            <MetricRow code="acs_median_household_income" obs={pick("acs_median_household_income")} geo={geo} />
            <MetricRow code="acs_owner_cost_burden_share" obs={pick("acs_owner_cost_burden_share")} geo={geo} />
          </div>
          <div>
            <MetricRow code="pmms_30yr_fixed_rate" obs={pickUS("pmms_30yr_fixed_rate")} geo={NATION} scope={national ? undefined : "U.S. value"} />
            <MetricRow code="pmms_15yr_fixed_rate" obs={pickUS("pmms_15yr_fixed_rate")} geo={NATION} scope={national ? undefined : "U.S. value"} />
            <MetricRow code="acs_median_gross_rent" obs={pick("acs_median_gross_rent")} geo={geo} />
            <MetricRow code="acs_renter_cost_burden_share" obs={pick("acs_renter_cost_burden_share")} geo={geo} />
          </div>
        </div>
      </Section>

      {/* 10. Employment and risk */}
      <Section
        n={8}
        id="sec-risk"
        title="Employment and economic risk"
        note="Labor and mortgage-performance stress are market conditions, not evidence that owners will sell."
      >
        <div className="grid gap-x-8 md:grid-cols-2">
          <div>
            {unemp ? <MetricRow code={unemp.metric_code} obs={unemp} geo={geo} /> : <MetricRow code="bls_unemployment_rate" geo={geo} />}
            <MetricRow code="qcew_employment" obs={pick("qcew_employment")} geo={geo} />
            <MetricRow code="qcew_avg_annual_pay" obs={pick("qcew_avg_annual_pay")} geo={geo} />
          </div>
          <div>
            <MetricRow code="cfpb_mortgages_90_plus_days_delinquent_pct" obs={pick("cfpb_mortgages_90_plus_days_delinquent_pct")} geo={geo} />
            <MetricRow code="nmdb_share_90_plus_days_past_due" obs={pick("nmdb_share_90_plus_days_past_due")} geo={geo} />
            <MetricRow code="fema_nri_risk_score" obs={pick("fema_nri_risk_score")} geo={geo} />
          </div>
        </div>
      </Section>

      {/* 11. Signals and forecasts */}
      <Section
        n={9}
        id="sec-signals"
        title="Emerging signals and predictive models"
        note="Rankings are observed values for the latest release, not predictions. Forecasts are experimental, evaluated walk-forward, and not approved for decisions."
        links={
          <>
            <Link href={sel.href("/explore/", { geo: key, tab: "signals" })}>All signals</Link>
            <Link href={loc("/forecasts/")}>Predictive models</Link>
            <Link href={sel.href("/forecasts/#backtesting")}>Backtests</Link>
            <Link href={sel.href("/screener/")}>Full screener</Link>
          </>
        }
      >
        {(geo.type === "county" || geo.type === "metro") && <GeoIndicesPanel geo={geo} />}
        <div className="seg-toggle mb-2 flex flex-wrap gap-1.5" role="group" aria-label="Metro screen">
          {(Object.keys(SCREENERS) as ScreenerKey[]).map((k) => (
            <button key={k} type="button" aria-pressed={screener === k} onClick={() => setScreener(k)}>
              {SCREENERS[k].label}
            </button>
          ))}
        </div>
        <Async state={ranked} empty="No metro rankings for this indicator and date.">
          {(env) => (
            <>
              <table className="data">
                <caption className="sr-only">Metros ranked by {metrics.name(sc.metric)}</caption>
                <thead>
                  <tr>
                    <th scope="col" className="num">Rank</th>
                    <th scope="col">Metro area</th>
                    <th scope="col">Period</th>
                    <th scope="col" className="num">Value</th>
                    <th scope="col" className="num">MOE (90%)</th>
                    <th scope="col" className="num">Pctile</th>
                    <th scope="col">Reliability</th>
                  </tr>
                </thead>
                <tbody>
                  {env.data.rows.map((row) => (
                    <tr key={row.geo_id}>
                      <td className="num">{row.rank}</td>
                      <td>
                        <button type="button" className="underline text-left" onClick={() => sel.update({ geo: `metro:${row.geo_id}` })}>
                          {row.name ?? row.geo_id}
                        </button>
                      </td>
                      <td>{row.period_label}</td>
                      <td className="num font-semibold">{formatValue(row.value, row.unit)}</td>
                      <td className="num text-ink-2">{formatMoe(row.moe, row.unit) ?? "—"}</td>
                      <td className="num">{row.percentile}</td>
                      <td>
                        <ReliabilityBadge grade={row.reliability} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-1 text-[11px] text-ink-2">
                {metrics.name(sc.metric)} <EvidenceBadge code={sc.metric} /> · {env.page?.total.toLocaleString() ?? env.data.rows.length} metros with reliable values
                {env.data.excluded_unreliable > 0 && ` · ${env.data.excluded_unreliable} excluded as unreliable`} · release <code>{env.data.release_id}</code>
              </p>
            </>
          )}
        </Async>
      </Section>

      {/* 12. Coverage and methodology */}
      <Section
        n={10}
        id="sec-coverage"
        title="Data coverage and methodology"
        links={
          <>
            <Link href={sel.href("/coverage/")}>Coverage by geography</Link>
            <Link href={sel.href("/data/#sources")}>Source registry</Link>
            <Link href={sel.href("/data/#methodology")}>Methodology</Link>
          </>
        }
      >
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-2" aria-label="Evidence classes">
          <span className="kpi-label">Evidence classes</span>
          {(["observed", "proxy", "derived", "model_estimate", "forecast", "scenario"] as const).map((c) => (
            <span key={c} className="flex items-center gap-1">
              <EvidenceBadge cls={c} />
            </span>
          ))}
          <span>Hover or focus a label for its meaning.</span>
        </div>
        {health.loading && !sid && <p role="status" className="text-xs text-ink-2">Loading snapshot…</p>}
        <Async state={rels}>
          {(d) => {
            const sources = summarizeReleases(d.data);
            if (!sources.length) return <Notice title="No releases in this snapshot" />;
            const dated = sources.filter((x) => x.latestAvailable !== null);
            const undated = sources.filter((x) => x.latestAvailable === null);
            const fresh = new Map((freshness.data?.data.sources ?? []).map((f) => [f.source_id, f]));
            const sum = freshness.data?.data.summary;
            return (
              <>
                <p className="mb-2 text-xs text-ink-2">
                  {sources.length} sources · {d.data.length.toLocaleString()} releases
                  {sum && (
                    <>
                      {" "}
                      · freshness check {freshness.data!.data.checked_on}: {sum.fresh} current
                      {sum.stale_period > 0 && `, ${sum.stale_period} behind schedule`}
                      {sum.missing > 0 && `, ${sum.missing} gated or missing`}
                    </>
                  )}
                </p>
                <table className="data" data-testid="data-dates">
                  <thead>
                    <tr>
                      <th scope="col">Source</th>
                      <th scope="col">Latest release</th>
                      <th scope="col" className="num">Releases</th>
                      <th scope="col">Retrieved</th>
                      <th scope="col">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dated.map((s) => {
                      const f = fresh.get(s.source);
                      return (
                        <tr key={s.source}>
                          <th scope="row">{sourceName(s.source)}</th>
                          <td className="tabular">
                            {formatDate(s.latestAvailable)}
                            {s.unknownDates > 0 && <span className="text-ink-2"> · {s.unknownDates} undated</span>}
                          </td>
                          <td className="num">{s.releases}</td>
                          <td className="tabular">{formatDate(s.latestRetrieved)}</td>
                          <td>{f ? f.status.replaceAll("_", " ") : "—"}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {undated.length > 0 && (
                  <details className="mt-2 text-xs">
                    <summary className="cursor-pointer text-ink-2 hover:text-ink">
                      {undated.length} local and adapter sources without a known publication date
                    </summary>
                    <p className="mt-1 text-ink-2">
                      {undated.map((s) => `${sourceName(s.source)} (${s.releases}, retrieved ${formatDate(s.latestRetrieved)})`).join(" · ")}. Point-in-time views
                      exclude undated releases.
                    </p>
                  </details>
                )}
              </>
            );
          }}
        </Async>
        <div className="mt-4 grid gap-5 lg:grid-cols-2">
          {sid && (sel.snapshot || health.data?.data_status === "ready") && <MortgageCoverage snapshot={sid} />}
          <div className="space-y-2 text-xs text-ink-2">
            <h3 className="kpi-label">Methodological guardrails</h3>
            <p>
              <strong className="text-ink">ACS 1-year vs 5-year.</strong> 1-year covers areas of 65,000+ people; smaller areas use 5-year estimates. The two are
              never mixed in one comparison or trend line.
            </p>
            <p>
              <strong className="text-ink">Migration universes.</strong> IRS counts tax filers, Population Estimates count residents, ACS counts movers. Shown side
              by side, never combined.
            </p>
            <p>
              <strong className="text-ink">Estimates vs transactions.</strong> ACS home value is owners’ own estimate; HMDA loan amounts exclude down payments;
              appraisals are opinions of value. None is a recorded sale price.
            </p>
            <p>
              <strong className="text-ink">Forecasts.</strong> Population growth and property-value change are experimental and not approved for decisions.{" "}
              <Link className="underline" href={sel.href("/forecasts/#backtesting")}>
                See validation
              </Link>
              .
            </p>
          </div>
        </div>
      </Section>
    </div>
  );
}
