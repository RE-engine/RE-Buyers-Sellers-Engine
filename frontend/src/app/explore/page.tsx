"use client";

import Link from "next/link";
import { useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { Distribution } from "@/components/Distribution";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoIndicesPanel } from "@/components/GeoIndicesPanel";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { MetricCard } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { SegmentPeers } from "@/components/SegmentPeers";
import { Tabs } from "@/components/Tabs";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatGrowth, formatMoe, formatObservationValue, formatValue, missingReasonText, productName, sourceName, GEO_TYPE_LABEL } from "@/lib/format";
import { geoKey, useSelection, type GeoRef } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeographyDetail, Migration, Observation, Profile, Series, Signals } from "@/types/api";

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "buyers", label: "Buyers" },
  { id: "homeowners", label: "Homeowners" },
  { id: "housing", label: "Housing" },
  { id: "migration", label: "Migration" },
  { id: "peers", label: "Peers" },
  { id: "signals", label: "Signals" },
  { id: "trends", label: "Trends" },
];

const OVERVIEW = ["pep_population", "acs_households", "acs_homeownership_rate", "acs_median_home_value", "acs_median_gross_rent", "acs_median_household_income",
  "acs_price_to_income", "acs_vacancy_rate", "irs_net_migration_rate_filer", "acs_moved_past_year_rate", "hmda_purchase_originations"];
const BUYERS = ["hmda_purchase_originations", "hmda_purchase_origination_growth", "hmda_median_loan_amount", "hmda_median_applicant_income",
  "hmda_owner_occupied_share", "acs_median_household_income", "acs_moved_from_different_state_rate", "acs_moved_from_abroad_rate"];
const OWNERS = ["acs_homeownership_rate", "acs_owner_occupied_units", "acs_median_home_value", "acs_median_owner_costs", "acs_median_owner_costs_with_mortgage",
  "acs_median_real_estate_taxes", "acs_mortgaged_share", "acs_homeowner_vacancy_rate", "acs_price_to_income", "acs_owner_cost_burden_share",
  "acs_moved_past_year_rate", "bps_units_total", "bps_units_single_family"];
const HOUSING = ["acs_housing_units", "acs_vacancy_rate", "acs_rental_vacancy_rate", "acs_homeowner_vacancy_rate", "acs_households", "acs_average_household_size",
  "household_growth_rate", "housing_unit_growth_rate", "demand_pressure", "acs_median_year_built", "acs_built_2010_or_later_share", "acs_single_family_detached_share",
  "bps_units_total", "bps_units_single_family", "bps_units_multifamily_5plus", "acs_median_gross_rent", "acs_median_contract_rent", "acs_median_rent_to_income",
  "acs_renter_cost_burden_share", "acs_median_housing_costs", "acs_households_with_children_share", "acs_unemployment_rate", "qcew_employment", "qcew_avg_annual_pay",
  "acs_population", "pep_population", "pep_population_growth_rate"];
const UAD_METRICS: [string, string][] = [
  ["uad_median_appraised_value", "purchase"],
  ["uad_p25_appraised_value", "purchase"],
  ["uad_p75_appraised_value", "purchase"],
  ["uad_appraisal_count", "purchase"],
  ["uad_contract_to_appraised_ratio", "purchase"],
  ["uad_appraised_below_contract_share", "purchase"],
];
const PROPERTY_RECORD_METRICS = [
  "property_recorded_sales",
  "property_median_sale_price",
  "property_p25_sale_price",
  "property_p75_sale_price",
  "property_median_price_per_sqft",
  "property_turnover_rate",
  "property_residential_parcels",
  "property_median_assessed_value",
  "property_median_year_built",
  "property_median_building_sqft",
];
const CENSUS_NEW_HOME_METRICS = [
  "census_new_homes_sold",
  "census_new_homes_sold_saar",
  "census_new_homes_for_sale",
  "census_new_homes_months_supply",
  "census_new_home_median_price",
  "census_housing_starts",
  "census_housing_completions",
  "census_housing_under_construction",
  "census_rental_vacancy_rate",
  "census_homeowner_vacancy_rate",
  "census_homeownership_rate",
];
const HPI = ["fhfa_hpi_po_sa", "fhfa_hpi_at_nsa"];
const COUNTY_HPI = ["fhfa_hpi_county_annual_change", "fhfa_hpi_county_2000_base"];
const NMDB_STOCK_METRICS: [string, string][] = [
  ["nmdb_outstanding_mortgages", ""],
  ["nmdb_outstanding_balance", ""],
  ["nmdb_avg_outstanding_rate", ""],
  ["nmdb_avg_mark_to_market_ltv", ""],
  ["nmdb_avg_credit_score", ""],
  ["nmdb_avg_mortgage_payment", ""],
  ["nmdb_share_rate_below_3", ""],
  ["nmdb_share_rate_6_plus", ""],
  ["nmdb_share_ltv_over_100", ""],
  ["nmdb_share_30_89_days_past_due", ""],
  ["nmdb_share_90_plus_days_past_due", ""],
  ["nmdb_share_foreclosure_bankruptcy", ""],
  ["nmdb_share_forbearance", ""],
  ["nmdb_originations", "all"],
  ["nmdb_avg_origination_amount", "all"],
  ["nmdb_avg_origination_property_value", "all"],
  ["nmdb_avg_origination_rate", "purchase"],
  ["nmdb_first_time_buyer_share", "purchase"],
  ["nmdb_refinance_share", "all"],
];
const LOAN_LIMIT_METRICS = [
  "fhfa_conforming_loan_limit",
  "fhfa_conforming_loan_limit_2unit",
  "fhfa_conforming_loan_limit_3unit",
  "fhfa_conforming_loan_limit_4unit",
];
const LODES_WORKPLACE_METRICS: [string, string][] = [
  ["lodes_jobs", ""],
  ["lodes_jobs_by_earnings", "earnings_le_1250"],
  ["lodes_jobs_by_earnings", "earnings_1251_3333"],
  ["lodes_jobs_by_earnings", "earnings_gt_3333"],
];
const LODES_OD_METRICS = [
  "lodes_resident_workers",
  "lodes_live_and_work_in_county",
  "lodes_commuters_inbound",
  "lodes_commuters_outbound",
];
const CFPB_MPT_METRICS = [
  "cfpb_mortgages_30_89_days_delinquent_pct",
  "cfpb_mortgages_90_plus_days_delinquent_pct",
];
const FEMA_NRI_METRICS = [
  "fema_nri_risk_score",
  "fema_nri_expected_annual_loss",
  "fema_nri_expected_annual_loss_score",
  "fema_nri_social_vulnerability_score",
  "fema_nri_community_resilience_score",
];
const LABOR: [string, string][] = [["bls_unemployment_rate", "monthly"], ["bls_unemployment_rate", ""], ["bls_labor_force", "monthly"], ["bls_employed", "monthly"]];
const RDC_LISTING = [
  "rdc_active_listing_count",
  "rdc_new_listing_count",
  "rdc_pending_listing_count",
  "rdc_median_days_on_market",
  "rdc_price_reduced_share",
  "rdc_median_listing_price",
  "rdc_pending_ratio",
];

const TREND_PRESETS: [string, string][] = [
  ["fhfa_hpi_po_sa|quarterly", "FHFA HPI (PO SA)"],
  ["fhfa_hpi_at_nsa|quarterly", "FHFA HPI (All-Tx)"],
  ["uad_median_appraised_value|purchase", "UAD Appraised Value (Not Sale Price)"],
  ["pep_population|", "Population (PEP)"],
  ["acs_median_home_value|", "Median Home Value"],
  ["acs_median_contract_rent|", "Median Contract Rent"],
  ["irs_net_migration_rate_filer|", "IRS Net Migration"],
  ["bps_units_total|", "Permitted Units (BPS)"],
  ["qcew_employment|", "Covered Jobs (QCEW)"],
  ["bls_unemployment_rate|monthly", "Unemployment (Monthly)"],
];

const BUYER_SERIES = [
  { metric: "hmda_purchase_originations", category: "", label: "Purchase originations (HMDA)" },
  { metric: "hmda_median_loan_amount", category: "", label: "Median purchase loan" },
  { metric: "hmda_median_applicant_income", category: "", label: "Median applicant income" },
  { metric: "acs_median_household_income", category: "", label: "Median household income (ACS)" },
] as const;

const SELLER_SERIES = [
  { metric: "acs_vacancy_rate", category: "", label: "Vacancy rate (ACS)" },
  { metric: "acs_moved_past_year_rate", category: "", label: "Moved past year rate" },
  { metric: "bps_units_total", category: "", label: "Permitted housing units (BPS)" },
  { metric: "fhfa_hpi_po_sa", category: "quarterly", label: "FHFA HPI (PO SA)" },
] as const;

export default function ExplorePage() {
  const sel = useSelection();
  if (!sel.geo) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold">Market profile</h1>
        <div className="panel p-4 space-y-3">
          <GeoSearch snapshot={sel.snapshot} onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })} />
          <p className="text-xs text-ink-2">
            Choose a nation, Census region, state, metro, county, or school district to inspect buyers, homeowners, housing liquidity, migration, peers, and trends.
          </p>
          <div className="flex flex-wrap gap-2 text-xs">
            {[
              ["region:1", "Northeast Region (1)"],
              ["region:2", "Midwest Region (2)"],
              ["region:3", "South Region (3)"],
              ["region:4", "West Region (4)"],
            ].map(([rk, rlbl]) => (
              <button key={rk} type="button" className="btn-terminal py-0.5 text-[11px]" onClick={() => sel.update({ geo: rk })}>
                {rlbl}
              </button>
            ))}
          </div>
        </div>
      </div>
    );
  }
  return <ProfileView geo={sel.geo} key={geoKey(sel.geo)} />;
}

function ProfileView({ geo }: { geo: GeoRef }) {
  const sel = useSelection();
  const metrics = useMetrics();
  const base = `/geographies/${geo.type}/${geo.id}`;
  const detail = useApi<Envelope<GeographyDetail>>(apiUrl(base, { snapshot_id: sel.snapshot }));
  const profile = useApi<Envelope<Profile>>(apiUrl(`${base}/profile`, sel.apiParams));
  const tab = TABS.some((t) => t.id === sel.get("tab")) ? sel.get("tab")! : "overview";
  const name = detail.data?.data.vintages[0]?.name ?? geo.id;

  return (
    <div className="space-y-4">
      <div className="panel p-4">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1.5">
            <GeoBreadcrumbs
              geoType={geo.type}
              geoId={geo.id}
              geoName={name}
              geoVintage={detail.data?.data.vintages[0]?.geo_vintage}
              metros={detail.data?.data.metros}
            />
            <h1 className="text-xl font-semibold tracking-tight text-ink" data-testid="profile-title">
              {name}
            </h1>
            {detail.data?.data.metros && detail.data.data.metros.length > 0 && (
              <p className="text-xs text-ink-2">
                Parent metro:{" "}
                {detail.data.data.metros.slice(0, 2).map((m, idx) => (
                  <span key={`${m.cbsa}-${m.geo_vintage}`}>
                    {idx > 0 && ", "}
                    <Link className="text-accent underline" href={sel.href("/explore/", { geo: `metro:${m.cbsa}` })}>
                      {m.cbsa_title}
                    </Link>
                  </span>
                ))}
              </p>
            )}
            {detail.data?.data.members && detail.data.data.members.length > 0 && (
              <p className="text-xs text-ink-2">
                {detail.data.data.members.length} constituent counties ·{" "}
                <Link className="text-accent underline" href={sel.href("/map/", { map_geo: "metro" })}>
                  View on spatial map
                </Link>
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-end gap-2">
            <GeoSearch snapshot={sel.snapshot} label="Switch market" onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })} />
            <Link className="btn-terminal" href={sel.href("/compare/", { geos: geoKey(geo) })}>
              Compare…
            </Link>
            <Link className="btn-terminal" href={sel.href("/forecasts/", { geo: geoKey(geo) })}>
              Forecasts
            </Link>
            <a className="btn-terminal" href={apiUrl(`/reports/market/${geo.type}/${geo.id}`, sel.apiParams)} target="_blank" rel="noopener">
              Report
            </a>
            <a
              className="btn-terminal"
              href={apiUrl("/export.csv", { geo_type: geo.type, geo_id: geo.id, ...sel.apiParams, limit: 100000 })}
              download
            >
              Export CSV
            </a>
          </div>
        </div>
      </div>

      <SeriesBreaks breaks={detail.data?.data.series_breaks ?? []} />
      {sel.asOf && (
        <Notice kind="info" title={`Showing data available on ${sel.asOf}`}>
          Later releases and releases without a known publication date are hidden.
          {profile.data?.excluded_undated_releases && profile.data.excluded_undated_releases.length > 0 && (
            <> Excluded undated releases: {profile.data.excluded_undated_releases.map((u) => u.release_id).join(", ")}.</>
          )}
        </Notice>
      )}
      <Async state={profile} empty={`No observations for this geography${sel.asOf ? ` available by ${sel.asOf}` : ""}.`}>
        {(env) => (
          <Tabs tabs={TABS} active={tab} onChange={(t) => sel.update({ tab: t })}>
            <ProfileTab tab={tab} geo={geo} profile={env.data} names={metrics.name} caveat={(c) => metrics.byCode[c]?.caveat ?? null} />
            <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} excludedUndated={env.excluded_undated_releases} />
          </Tabs>
        )}
      </Async>
    </div>
  );
}

function releaseName(id: string | null): string {
  const pep = id?.match(/^pep_v(\d{4})$/);
  if (pep) return `PEP vintage ${pep[1]}`;
  const acs5 = id?.match(/^acs5_(\d{4})p?$/);
  if (acs5) return `ACS 5-year ${Number(acs5[1]) - 4}–${acs5[1]}`;
  return id ?? "unknown release";
}

const BREAK_TEXT: Record<string, (after: string, before: string) => string> = {
  boundary_changed: (a, b) => `The boundary changed under the same code: ${a} and earlier use the old boundary, ${b} and later the new one.`,
  created: (a, b) => `This code first appears in ${b} (absent in ${a}); earlier data for this area, if any, is under another code.`,
  retired: (a, b) => `This code last appears in ${a} (absent in ${b}); later data for this area, if any, is under another code.`,
};

/** Code and boundary changes: growth across them is not like for like, so the profile says so up front. */
function SeriesBreaks({ breaks }: { breaks: Record<string, string | null>[] }) {
  if (!breaks.length) return null;
  return (
    <div data-testid="series-breaks">
      <Notice kind="warning" title="Geography changed over time">
        <ul className="list-disc pl-5">
          {breaks.map((b, i) => (
            <li key={i}>{(BREAK_TEXT[b.event ?? ""] ?? ((a: string, c: string) => `${b.event} between ${a} and ${c}.`))(releaseName(b.after), releaseName(b.before))}</li>
          ))}
        </ul>
        <p className="mt-1 text-xs text-ink-2">Values from releases on either side of a change describe different areas. Compare them with care.</p>
      </Notice>
    </div>
  );
}

function InlineSeriesPanel({
  geo,
  presets,
  title,
}: {
  geo: GeoRef;
  presets: readonly { metric: string; category: string; label: string }[];
  title: string;
}) {
  const sel = useSelection();
  const [idx, setIdx] = useState(0);
  const opt = presets[idx] ?? presets[0];
  const series = useApi<Envelope<Series>>(
    apiUrl(`/geographies/${geo.type}/${geo.id}/series`, { metric: opt.metric, category: opt.category, ...sel.apiParams }),
  );
  return (
    <section className="panel p-3 space-y-2" aria-label={title}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
        <h2 className="panel-title">{title}</h2>
        <div className="flex flex-wrap gap-1.5">
          {presets.map((p, i) => (
            <button
              key={p.metric}
              type="button"
              aria-pressed={idx === i}
              onClick={() => setIdx(i)}
              className={`rounded border px-2 py-0.5 text-xs ${
                idx === i ? "border-ink bg-ink text-white" : "border-line bg-surface text-ink-2 hover:border-ink hover:text-ink"
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>
      <Async state={series} empty={`No historical observations for ${opt.label} in this geography.`}>
        {(env) => <LineChart segments={env.data.segments} unit={env.data.segments[0]?.unit ?? ""} title={opt.label} />}
      </Async>
    </section>
  );
}

function ProfileTab({ tab, geo, profile, names, caveat }: { tab: string; geo: GeoRef; profile: Profile; names: (c: string) => string; caveat: (c: string) => string | null }) {
  const sel = useSelection();
  const all = Object.values(profile).flat();
  const hasAcs1 = all.some((o) => o.product === "acs1");
  const acs = sel.get("acs") === "acs5" || sel.get("acs") === "acs1" ? sel.get("acs")! : hasAcs1 ? "acs1" : "acs5";
  const pick = (code: string, category = "") =>
    all.find((o) => o.metric_code === code && o.category === category && (o.source_id !== "acs" || o.product === acs));
  const cards = (codes: string[]) => (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {codes.map((c) => {
        const o = pick(c);
        return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
      })}
    </div>
  );
  const dist = (code: string, note?: string) => {
    const rows = all.filter((o) => o.metric_code === code && (o.source_id !== "acs" || o.product === acs));
    return rows.length ? <Distribution rows={rows} title={names(code)} note={note ?? caveat(code) ?? undefined} /> : null;
  };
  const hasHmda = all.some((o) => o.source_id === "hmda");
  const hasRdc = all.some((o) => o.metric_code.startsWith("rdc_"));

  const productToggle = (
    <fieldset className="mb-3 flex flex-wrap items-center gap-3 text-xs">
      <legend className="sr-only">ACS product</legend>
      <span className="font-semibold uppercase tracking-wider text-ink-2">ACS product:</span>
      {(["acs1", "acs5"] as const).map((p) => (
        <label key={p} className="flex items-center gap-1.5 text-ink">
          <input type="radio" name="acs-product" checked={acs === p} onChange={() => sel.update({ acs: p })} disabled={p === "acs1" && !hasAcs1} />
          {productName(p)}
          {p === "acs1" && !hasAcs1 && <span className="text-ink-2">(not published below 65,000 population)</span>}
        </label>
      ))}
    </fieldset>
  );
  const hmdaNotice = !hasHmda && (
    <Notice kind="info" title="Mortgage (HMDA) data not available for this geography">
      The selected snapshot and date have no HMDA observations for this market. Check mortgage coverage by release on the overview. Blank here means not published or not extracted, not zero lending.
    </Notice>
  );

  // Derived descriptive shares strictly from published distribution bins
  const yearMovedRows = all.filter((o) => o.metric_code === "acs_year_moved_in_distribution" && o.product === acs && o.value !== null);
  const totalMoved = yearMovedRows.reduce((s, r) => s + (r.value ?? 0), 0);
  const longTenure = yearMovedRows
    .filter((r) => /2009|2000|1999|1989|before|earlier/i.test(r.category))
    .reduce((s, r) => s + (r.value ?? 0), 0);
  const recentMovers = yearMovedRows
    .filter((r) => /2021|2022|2023|2024|later/i.test(r.category))
    .reduce((s, r) => s + (r.value ?? 0), 0);

  const ownerAgeRows = all.filter((o) => o.metric_code === "acs_owner_age_distribution" && o.product === acs && o.value !== null);
  const totalOwnerAge = ownerAgeRows.reduce((s, r) => s + (r.value ?? 0), 0);
  const seniorOwners = ownerAgeRows
    .filter((r) => /65|75|85/i.test(r.category))
    .reduce((s, r) => s + (r.value ?? 0), 0);

  const medIncome = pick("acs_median_household_income");
  const medHome = pick("acs_median_home_value");
  const hmdaIncome = pick("hmda_median_applicant_income");
  const hmdaLoan = pick("hmda_median_loan_amount");

  switch (tab) {
    case "overview":
      return (
        <div className="space-y-4">
          {productToggle}
          {cards(OVERVIEW)}
          {hmdaNotice}
          {(geo.type === "county" || geo.type === "metro") && <GeoIndicesPanel geo={geo} />}
        </div>
      );
    case "buyers":
      return (
        <div className="space-y-4">
          {productToggle}
          <Notice kind="info" title="Aggregate Buyer Intelligence & Fair-Housing Guardrail">
            Demographic, income, and HMDA origination distributions reflect aggregate market conditions only. They are never individual-level
            predictions, buyer targeting lists, or lending eligibility determinations.
          </Notice>
          {hmdaNotice}
          <section className="panel p-3" aria-label="Purchasing power summary">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
              <h2 className="panel-title">Purchasing Power, Affordability &amp; Leverage Context</h2>
              <div className="flex flex-wrap gap-3 text-xs">
                <Link href={sel.href("/scenarios/", { geo: geoKey(geo) })} className="text-accent underline">
                  Run mortgage payment stress test →
                </Link>
                <Link href={sel.href("/compare/", { geos: geoKey(geo), metric: "acs_price_to_income" })} className="text-accent underline">
                  Regional affordability compare →
                </Link>
              </div>
            </div>
            <div className="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
              <div className="rounded border border-line bg-surface-2 p-2.5">
                <span className="text-ink-2">ACS Median Household Income</span>
                <p className="mt-1 text-base font-semibold tabular">
                  {formatObservationValue(medIncome?.value, medIncome?.unit, medIncome?.quality_flags, "acs_median_household_income")}
                </p>
                <span className="text-[10px] text-good">Direct survey estimate (all households)</span>
              </div>
              <div className="rounded border border-line bg-surface-2 p-2.5">
                <span className="text-ink-2">HMDA Median Applicant Income</span>
                <p className="mt-1 text-base font-semibold tabular">{formatValue(hmdaIncome?.value, hmdaIncome?.unit)}</p>
                <span className="text-[10px] text-accent">Direct loan-applicant measurement</span>
              </div>
              <div className="rounded border border-line bg-surface-2 p-2.5">
                <span className="text-ink-2">Median Purchase Loan</span>
                <p className="mt-1 text-base font-semibold tabular">{formatValue(hmdaLoan?.value, hmdaLoan?.unit)}</p>
                <span className="text-[10px] text-warn">Proxy: excludes cash purchases</span>
              </div>
              <div className="rounded border border-line bg-surface-2 p-2.5">
                <span className="text-ink-2">Loan-to-Median-Value Ratio</span>
                <p className="mt-1 text-base font-semibold tabular">
                  {hmdaLoan?.value && medHome?.value ? `${((100 * hmdaLoan.value) / medHome.value).toFixed(1)}%` : "Unavailable"}
                </p>
                <span className="text-[10px] text-warn">Derived proxy (different universes)</span>
              </div>
            </div>
          </section>
          {cards(BUYERS)}
          <div className="grid gap-3 lg:grid-cols-2">
            {dist("hmda_applicant_age_distribution", "Applicants on originated home-purchase loans, by age. Aggregate counts only; no individual records.")}
            {dist("acs_household_income_distribution")}
          </div>
          <InlineSeriesPanel geo={geo} presets={BUYER_SERIES} title="Historical Buyer Activity & Income Indicators" />
        </div>
      );
    case "homeowners":
      return (
        <div className="space-y-4">
          {productToggle}
          <Notice kind="info" title="Seller & Supply Taxonomy (Aggregate Only — Never Individual Intent)">
            Homeowner tenure, age distributions, and vacancy are <strong>aggregate demographic proxies</strong>, never predictors of an individual
            homeowner&apos;s intent to sell. ACS home values are owner-reported estimates, not recorded sale prices.
          </Notice>
          {(totalMoved > 0 || totalOwnerAge > 0) && (
            <section className="panel p-3" aria-label="Seller tenure and age indicators">
              <h2 className="panel-title border-b border-line pb-2">Owner Tenure, Mobility &amp; Demographic Turnover Signals</h2>
              <div className="mt-2 grid gap-3 sm:grid-cols-3 text-xs">
                <div className="rounded border border-line bg-surface-2 p-2.5">
                  <span className="text-ink-2">Recent movers (moved 2021 or later)</span>
                  <p className="mt-1 text-base font-semibold tabular">
                    {totalMoved > 0 ? `${((100 * recentMovers) / totalMoved).toFixed(1)}%` : "Unavailable"}
                  </p>
                </div>
                <div className="rounded border border-line bg-surface-2 p-2.5">
                  <span className="text-ink-2">Long-tenure owners (pre-2010 move-in)</span>
                  <p className="mt-1 text-base font-semibold tabular">
                    {totalMoved > 0 ? `${((100 * longTenure) / totalMoved).toFixed(1)}%` : "Unavailable"}
                  </p>
                </div>
                <div className="rounded border border-line bg-surface-2 p-2.5">
                  <span className="text-ink-2">Senior householders (age 65+)</span>
                  <p className="mt-1 text-base font-semibold tabular">
                    {totalOwnerAge > 0 ? `${((100 * seniorOwners) / totalOwnerAge).toFixed(1)}%` : "Unavailable"}
                  </p>
                </div>
              </div>
            </section>
          )}
          {cards(OWNERS)}

          {hasRdc ? (
            <section className="space-y-2" aria-label="Listing and inventory indicators">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">Direct Listing &amp; Inventory Indicators (Realtor.com)</h2>
              {cards(RDC_LISTING)}
            </section>
          ) : (
            <Notice kind="info" title="Direct Listing, Days-on-Market & Price-Cut Data Gated (Owner Decision 18)">
              Direct listing activity (<code>rdc_active_listing_count</code>, <code>rdc_median_days_on_market</code>, <code>rdc_price_reduced_share</code>,
              and <code>rdc_pending_ratio</code>) is withheld pending owner licensing approval (owner item 18). Current seller-pressure metrics rely
              on <strong>demographic and supply proxies</strong> (ACS vacancy rate, mover turnover rate, Census BPS permitted units, and FHFA price
              momentum) rather than live MLS/listing feeds.
            </Notice>
          )}

          <div className="grid gap-3 lg:grid-cols-2">
            {dist("acs_owner_age_distribution")}
            {dist("acs_year_moved_in_distribution")}
          </div>
          <InlineSeriesPanel geo={geo} presets={SELLER_SERIES} title="Historical Seller, Turnover & Supply Indicators" />
        </div>
      );
    case "housing":
      return (
        <div className="space-y-4">
          {productToggle}
          {cards(HOUSING)}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {HPI.map((c) => {
              const o = pick(c, "quarterly");
              return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
            })}
          {COUNTY_HPI.map((c) => {
            const o = pick(c);
            return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
          })}
          </div>
          {UAD_METRICS.some(([c, cat]) => pick(c, cat)) && (
            <section aria-label="FHFA UAD appraisal aggregates" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                FHFA Uniform Appraisal Dataset (UAD) — Appraised Value (Not a Recorded Sale Price)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {UAD_METRICS.map(([c, cat]) => {
                  const o = pick(c, cat);
                  return o ? <MetricCard key={`${c}|${cat}`} obs={o} name={`${names(c)} (${cat})`} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
          {PROPERTY_RECORD_METRICS.some((c) => pick(c)) && (
            <section aria-label="Recorded deed sales and parcel roll" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                Recorded Residential Sales &amp; Assessor Parcel Roll (Open-Data Jurisdictions; Assessments Separated from Sale Prices)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {PROPERTY_RECORD_METRICS.map((c) => {
                  const o = pick(c);
                  return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
          {CENSUS_NEW_HOME_METRICS.some((c) => pick(c)) && (
            <section aria-label="Census new construction and HVS rates" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                Census New-Home Construction &amp; CPS/HVS Vacancy (New Construction Only — Not Existing MLS)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {CENSUS_NEW_HOME_METRICS.map((c) => {
                  const o = pick(c);
                  return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
          <div className="grid gap-3 lg:grid-cols-3">
            {dist("acs_vacancy_status_distribution")}
            {dist("acs_year_built_distribution")}
            {dist("acs_units_in_structure_distribution")}
          </div>
          {LABOR.some(([c, cat]) => pick(c, cat)) && (
            <section aria-label="Labor market" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">Labor market (BLS LAUS, not seasonally adjusted)</h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {LABOR.map(([c, cat]) => {
                  const o = pick(c, cat);
                  return o ? <MetricCard key={`${c}|${cat}`} obs={o} name={`${names(c)}${cat ? ", latest month" : ", annual average"}`} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
          {NMDB_STOCK_METRICS.some(([c, cat]) => pick(c, cat)) && (
            <section aria-label="FHFA NMDB sampled mortgage statistics" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                FHFA National Mortgage Database (NMDB) — 5% Credit-Bureau Sample (Not Recorded Sale Prices; Null Means Suppressed/Unpublished)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {NMDB_STOCK_METRICS.map(([c, cat]) => {
                  const o = pick(c, cat);
                  return o ? <MetricCard key={`${c}|${cat}`} obs={o} name={`${names(c)}${cat ? ` (${cat})` : ""}`} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
          {LOAN_LIMIT_METRICS.some((c) => pick(c)) && (
            <section aria-label="FHFA conforming loan limits" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                FHFA Conforming Loan Limits (Statutory Caps by Acquisition Year)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {LOAN_LIMIT_METRICS.map((c) => {
                  const o = pick(c);
                  return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
          {LODES_WORKPLACE_METRICS.some(([c, cat]) => pick(c, cat)) && (
            <section aria-label="Census LEHD LODES workplace jobs" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                Census LEHD LODES8 Workplace Employment (Jobs Located Here — Not Residents)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {LODES_WORKPLACE_METRICS.map(([c, cat]) => {
                  const o = pick(c, cat);
                  return o ? <MetricCard key={`${c}|${cat}`} obs={o} name={`${names(c)}${cat ? ` (${cat.replaceAll("_", " ")})` : ""}`} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
          {LODES_OD_METRICS.some((c) => pick(c)) && (
            <section aria-label="County commuting flows" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                Census LEHD LODES8 County Commuting Flows (2024 OD; Excludes Alaska &amp; Michigan)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {LODES_OD_METRICS.map((c) => {
                  const o = pick(c);
                  return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
                })}
              </div>
              {(() => {
                const topOutbound = all
                  .filter((o) => o.metric_code === "lodes_commuters_outbound_to" && o.value !== null)
                  .sort((a, b) => (b.value ?? 0) - (a.value ?? 0))
                  .slice(0, 5);
                const topInbound = all
                  .filter((o) => o.metric_code === "lodes_commuters_inbound_from" && o.value !== null)
                  .sort((a, b) => (b.value ?? 0) - (a.value ?? 0))
                  .slice(0, 5);
                if (!topOutbound.length && !topInbound.length) return null;
                return (
                  <div className="grid gap-3 md:grid-cols-2 text-xs">
                    {topOutbound.length > 0 && (
                      <div className="panel overflow-hidden">
                        <div className="panel-header">
                          <h3 className="panel-title text-xs">Top Outbound Work Destinations</h3>
                        </div>
                        <div className="overflow-x-auto">
                          <table className="data">
                            <thead>
                              <tr>
                                <th scope="col">Work County FIPS</th>
                                <th scope="col" className="num">Commuters</th>
                              </tr>
                            </thead>
                            <tbody>
                              {topOutbound.map((o) => (
                                <tr key={o.category}>
                                  <td>
                                    <Link href={sel.href("/explore/", { geo: `county:${o.category}` })} className="font-mono text-accent underline">
                                      county:{o.category}
                                    </Link>
                                  </td>
                                  <td className="num tabular">{formatValue(o.value, o.unit)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                    {topInbound.length > 0 && (
                      <div className="panel overflow-hidden">
                        <div className="panel-header">
                          <h3 className="panel-title text-xs">Top Inbound Worker Origins</h3>
                        </div>
                        <div className="overflow-x-auto">
                          <table className="data">
                            <thead>
                              <tr>
                                <th scope="col">Residence County FIPS</th>
                                <th scope="col" className="num">Commuters</th>
                              </tr>
                            </thead>
                            <tbody>
                              {topInbound.map((o) => (
                                <tr key={o.category}>
                                  <td>
                                    <Link href={sel.href("/explore/", { geo: `county:${o.category}` })} className="font-mono text-accent underline">
                                      county:{o.category}
                                    </Link>
                                  </td>
                                  <td className="num tabular">{formatValue(o.value, o.unit)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })()}
            </section>
          )}
          {CFPB_MPT_METRICS.some((c) => pick(c)) && (
            <section aria-label="CFPB mortgage delinquency" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                CFPB Mortgage Performance Trends (5% NMDB Sample — Areas With 1,000+ Sampled Loans Only)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {CFPB_MPT_METRICS.map((c) => {
                  const o = pick(c);
                  return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
          {FEMA_NRI_METRICS.some((c) => pick(c)) && (
            <section aria-label="FEMA National Risk Index" className="space-y-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-2">
                FEMA National Risk Index (Dec 2025 Planning Index — Not a Parcel Engineering Assessment or Insurance Quote)
              </h2>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
                {FEMA_NRI_METRICS.map((c) => {
                  const o = pick(c);
                  return o ? <MetricCard key={c} obs={o} name={names(c)} caveat={caveat(c)} /> : null;
                })}
              </div>
            </section>
          )}
        </div>
      );
    case "migration":
      return <MigrationTab geo={geo} />;
    case "peers":
      return <SegmentPeers geo={geo} />;
    case "signals":
      return <SignalsTab geo={geo} names={names} />;
    default:
      return <TrendsTab geo={geo} profile={all} names={names} />;
  }
}

function MigrationTab({ geo }: { geo: GeoRef }) {
  const sel = useSelection();
  const m = useApi<Envelope<Migration>>(apiUrl(`/geographies/${geo.type}/${geo.id}/migration`, sel.apiParams));
  const s = useApi<Envelope<Series>>(apiUrl(`/geographies/${geo.type}/${geo.id}/series`, { metric: "irs_net_migration_rate_filer", ...sel.apiParams }));
  const byPeriod = (rows: Observation[]) => {
    const periods = [...new Set(rows.map((r) => r.period_label))];
    const codes = [...new Set(rows.map((r) => r.metric_code))];
    return { periods, codes, get: (p: string, c: string) => rows.find((r) => r.period_label === p && r.metric_code === c) };
  };
  const metrics = useMetrics();
  const table = (rows: Observation[], caption: string, codes?: string[]) => {
    const t = byPeriod(rows);
    const cols = codes ? codes.filter((c) => t.codes.includes(c)) : t.codes;
    if (!rows.length) return <p className="text-sm text-ink-2">{caption}: no published values.</p>;
    const mixed = new Set(rows.map((r) => r.release_id)).size > 1;
    return (
      <div className="panel overflow-hidden">
        <div className="panel-header">
          <h3 className="panel-title">{caption}</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Period</th>
                {cols.map((c) => (
                  <th key={c} scope="col" className="num">
                    {metrics.name(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {t.periods.map((p) => (
                <tr key={p}>
                  <th scope="row" className="!font-normal !normal-case !tracking-normal !text-ink">
                    {p}
                    {mixed && <span className="block text-[11px] text-ink-2">{rows.find((r) => r.period_label === p)?.release_id}</span>}
                  </th>
                  {cols.map((c) => {
                    const o = t.get(p, c);
                    return (
                      <td key={c} className="num" title={o?.value === null ? missingReasonText(o?.missing_reason) : undefined}>
                        {o ? formatValue(o.value, o.unit) : "—"}
                        {o?.moe != null && <span className="block text-[11px] text-ink-2">{formatMoe(o.moe, o.unit)}</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    );
  };
  return (
    <Async state={m} empty="No migration data for this geography.">
      {(env) => {
        const latestInAgi = env.data.irs_filer_migration.find((r) => r.metric_code === "irs_inflow_agi" && r.value !== null);
        const latestOutAgi = env.data.irs_filer_migration.find((r) => r.metric_code === "irs_outflow_agi" && r.value !== null);
        const latestInRet = env.data.irs_filer_migration.find((r) => r.metric_code === "irs_inflow_returns" && r.value !== null);
        const latestOutRet = env.data.irs_filer_migration.find((r) => r.metric_code === "irs_outflow_returns" && r.value !== null);
        return (
          <div className="space-y-4">
            <Notice kind="info" title="Three different universes">
              IRS counts people on matched tax returns, PEP counts residents, and ACS asks where people lived a year earlier. They are shown separately and never summed.
            </Notice>
            {(latestInAgi || latestOutAgi) && (
              <section className="panel p-3" aria-label="IRS migration AGI flows">
                <h3 className="panel-title border-b border-line pb-2">Filer Income Flows (IRS SOI Adjusted Gross Income)</h3>
                <div className="mt-2 grid gap-3 sm:grid-cols-3 text-xs">
                  <div className="rounded border border-line bg-surface-2 p-2.5">
                    <span className="text-ink-2">Inflow AGI ({latestInAgi?.period_label})</span>
                    <p className="mt-1 text-base font-semibold tabular">{formatValue(latestInAgi?.value, latestInAgi?.unit)}</p>
                  </div>
                  <div className="rounded border border-line bg-surface-2 p-2.5">
                    <span className="text-ink-2">Outflow AGI ({latestOutAgi?.period_label})</span>
                    <p className="mt-1 text-base font-semibold tabular">{formatValue(latestOutAgi?.value, latestOutAgi?.unit)}</p>
                  </div>
                  <div className="rounded border border-line bg-surface-2 p-2.5">
                    <span className="text-ink-2">Mean AGI per Inflow / Outflow Return</span>
                    <p className="mt-1 text-sm font-semibold tabular">
                      {latestInAgi?.value && latestInRet?.value ? formatValue(latestInAgi.value / latestInRet.value, "thousand USD") : "—"} vs{" "}
                      {latestOutAgi?.value && latestOutRet?.value ? formatValue(latestOutAgi.value / latestOutRet.value, "thousand USD") : "—"}
                    </p>
                  </div>
                </div>
              </section>
            )}
            {s.data && s.data.data.segments.length > 0 && (
              <div className="panel p-3">
                <LineChart segments={s.data.data.segments} unit="percent" title="IRS net migration rate (filers), by filing-year pair" />
              </div>
            )}
            {table(env.data.irs_filer_migration, "IRS filer migration", [
              "irs_inflow_individuals", "irs_outflow_individuals", "irs_net_migration_individuals", "irs_net_domestic_migration_individuals",
              "irs_net_international_migration_individuals", "irs_net_migration_rate_filer"])}
            {table(env.data.pep_components_latest_vintage, "Population Estimates components of change (most recent vintage for each period; release shown per row)")}
            {(["acs1", "acs5"] as const).map((p) => {
              const rows = env.data.acs_mobility.filter((o) => o.product === p);
              return rows.length ? <div key={p}>{table(rows, `ACS mobility, ${productName(p)} (percent of population 1 year and over)`)}</div> : null;
            })}
            <QualityNotice notes={env.notes} attribution={env.attribution} />
          </div>
        );
      }}
    </Async>
  );
}

const DIRECTION: Record<string, string> = {
  up: "▲ Up",
  down: "▼ Down",
  unchanged: "■ Unchanged",
  no_significant_change: "◆ No significant change",
  unknown: "? Cannot be tested",
};

function SignalsTab({ geo, names }: { geo: GeoRef; names: (c: string) => string }) {
  const sel = useSelection();
  const metrics = useMetrics();
  const s = useApi<Envelope<Signals>>(apiUrl(`/geographies/${geo.type}/${geo.id}/signals`, sel.apiParams));
  return (
    <Async state={s} empty="No signal inputs for this geography.">
      {(env) => {
        const d = env.data;
        return (
          <div className="space-y-4">
            <div className="panel overflow-hidden">
              <div className="panel-header">
                <h2 className="panel-title">Recent change and peer percentile</h2>
              </div>
              <div className="overflow-x-auto">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Measure</th>
                      <th scope="col">Latest</th>
                      <th scope="col" className="num">Value</th>
                      <th scope="col" className="num">Previous</th>
                      <th scope="col" className="num">Change</th>
                      <th scope="col" className="num">Percentile</th>
                      <th scope="col">Peer group</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.trends.map((t) => (
                      <tr key={t.signal}>
                        <th scope="row" className="!font-normal !normal-case !tracking-normal !text-ink">{names(t.metric_code)}</th>
                        <td>{t.latest?.period_label ?? "—"}</td>
                        <td className="num">{formatValue(t.latest?.value, metrics.byCode[t.metric_code]?.unit)}</td>
                        <td className="num">{formatValue(t.previous?.value, metrics.byCode[t.metric_code]?.unit)}</td>
                        <td className="num">{t.change === null ? "—" : formatValue(t.change, "percentage points")}</td>
                        <td className="num">{t.percentile ?? (t.percentile_withheld ? "withheld" : "—")}</td>
                        <td className="text-xs text-ink-2">{t.peer_group}</td>
                      </tr>
                    ))}
                    {d.home_price_momentum && (
                      <tr>
                        <th scope="row" className="!font-normal !normal-case !tracking-normal !text-ink">{names(d.home_price_momentum.metric_code)}: 4-quarter change</th>
                        <td>{d.home_price_momentum.period_end}</td>
                        <td className="num">{formatGrowth(d.home_price_momentum.four_quarter_change)}</td>
                        <td className="num">{d.home_price_momentum.compared_with}</td>
                        <td className="num">—</td>
                        <td className="num">{d.home_price_momentum.percentile ?? "—"}</td>
                        <td className="text-xs text-ink-2">{d.home_price_momentum.peer_group}</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
            <div className="panel overflow-hidden">
              <div className="panel-header">
                <h2 className="panel-title">ACS estimate changes, tested at 90% confidence</h2>
              </div>
              <div className="overflow-x-auto">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Measure</th>
                      <th scope="col">Product</th>
                      <th scope="col">Compared</th>
                      <th scope="col" className="num">Latest</th>
                      <th scope="col" className="num">Change</th>
                      <th scope="col">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.acs_changes.map((c) => {
                      const unit = metrics.byCode[c.metric_code]?.unit;
                      return (
                        <tr key={`${c.metric_code}-${c.product}`}>
                          <th scope="row" className="!font-normal !normal-case !tracking-normal !text-ink">{names(c.metric_code)}</th>
                          <td>{productName(c.product)}</td>
                          <td>{c.previous?.period_label ?? "—"} → {c.latest?.period_label ?? "—"}</td>
                          <td className="num">{formatValue(c.latest?.value, unit)}</td>
                          <td className="num">{c.percent_change === null ? "—" : `${c.percent_change > 0 ? "+" : ""}${c.percent_change}%`}</td>
                          <td>{DIRECTION[c.direction]}{c.significant_90 ? " (significant)" : ""}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
            <QualityNotice notes={env.notes} attribution={env.attribution} />
          </div>
        );
      }}
    </Async>
  );
}

function TrendsTab({ geo, profile, names }: { geo: GeoRef; profile: Observation[]; names: (c: string) => string }) {
  const sel = useSelection();
  const options = [
    ...new Map(
      profile
        .filter((o) => !o.metric_code.endsWith("_distribution") && !o.category.startsWith("naics_"))
        .map((o) => [`${o.metric_code}|${o.category}`, o]),
    ).values(),
  ].sort((a, b) => names(a.metric_code).localeCompare(names(b.metric_code)));
  const optionKeys = new Set(options.map((o) => `${o.metric_code}|${o.category}`));
  const chosen = sel.get("metric") ?? "pep_population";
  const opt = options.find((o) => `${o.metric_code}|${o.category}` === chosen || o.metric_code === chosen) ?? options[0];
  const s = useApi<Envelope<Series>>(
    opt ? apiUrl(`/geographies/${geo.type}/${geo.id}/series`, { metric: opt.metric_code, category: opt.category, ...sel.apiParams }) : null,
  );
  return (
    <div className="space-y-3">
      <div className="panel p-3 space-y-2.5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Measure
            <select
              className="control-input max-w-[min(28rem,100%)] min-w-0"
              value={opt ? `${opt.metric_code}|${opt.category}` : ""}
              onChange={(e) => sel.update({ metric: e.target.value })}
            >
              {options.map((o) => (
                <option key={`${o.metric_code}|${o.category}`} value={`${o.metric_code}|${o.category}`}>
                  {names(o.metric_code)}
                  {o.category ? ` (${o.category})` : ""} · {sourceName(o.source_id)}
                </option>
              ))}
            </select>
          </label>
          {s.data && (
            <button
              type="button"
              className="btn-terminal"
              onClick={() => {
                const env = s.data!;
                const rows = env.data.segments.flatMap((sg) =>
                  sg.points.map((p) => [p.period_label, p.period_end, sg.product, sg.geo_vintage, p.value, p.moe, sg.unit, p.release_id, p.available_from, p.missing_reason]),
                );
                downloadCsv(
                  `series-${geo.type}-${geo.id}-${env.data.metric}.csv`,
                  buildCsv(["period", "period_end", "product", "geo_vintage", "value", "moe", "unit", "release_id", "available_from", "missing_reason"], rows, {
                    snapshotId: env.snapshot_id,
                    asOf: env.available_as_of,
                    attribution: env.attribution,
                  }),
                );
              }}
            >
              Export Series CSV
            </button>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-ink-2">Quick presets:</span>
          {TREND_PRESETS.filter(([k]) => optionKeys.has(k)).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              onClick={() => sel.update({ metric: k })}
              className={`rounded border px-2 py-0.5 text-xs ${
                opt && `${opt.metric_code}|${opt.category}` === k
                  ? "border-ink bg-ink text-white"
                  : "border-line bg-surface text-ink-2 hover:border-ink hover:text-ink"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>
      <Async state={s}>
        {(env) => (
          <div className="panel p-3">
            <LineChart segments={env.data.segments} unit={env.data.segments[0]?.unit ?? ""} title={names(env.data.metric)} />
            <QualityNotice notes={env.notes} attribution={env.attribution} />
          </div>
        )}
      </Async>
    </div>
  );
}
