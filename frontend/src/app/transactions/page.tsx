"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoSearch } from "@/components/GeoSearch";
import { MetricCard } from "@/components/MetricCard";
import { PropertyArchitecturePanel } from "@/components/PropertyArchitecturePanel";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { flagText, formatValue, GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, Observation, Profile, PropertyTransactionSummary, Rankings } from "@/types/api";

export default function PropertyTransactionsPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const activeGeo = sel.geo ?? { type: "county" as const, id: "48453" };
  const summaryGeoSupported = activeGeo.type === "state" || activeGeo.type === "county";

  const [tractGeoId, setTractGeoId] = useState("");
  const [minDate, setMinDate] = useState("");

  const profile = useApi<Envelope<Profile>>(apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}/profile`, sel.apiParams));
  const hmdaRankings = useApi<Envelope<Rankings>>(
    apiUrl("/rankings", {
      metric: "hmda_purchase_originations",
      geo_type: activeGeo.type === "state" || activeGeo.type === "metro" ? activeGeo.type : "county",
      state: activeGeo.type === "county" ? activeGeo.id.slice(0, 2) : null,
      limit: 20,
      ...sel.apiParams,
    }),
  );

  const summaryTargetType = /^\d{11}$/.test(tractGeoId.trim()) ? "tract" : summaryGeoSupported ? activeGeo.type : null;
  const summaryTargetId = summaryTargetType === "tract" ? tractGeoId.trim() : summaryTargetType ? activeGeo.id : null;

  // V9 /transactions/summary: state, county, or tract only; property_type and arms_length=false are refused (422).
  const txSummary = useApi<Envelope<PropertyTransactionSummary>>(
    summaryTargetType && summaryTargetId
      ? apiUrl("/transactions/summary", {
          geo_type: summaryTargetType,
          geo_id: summaryTargetId,
          residential_only: true,
          since: minDate || undefined,
          snapshot_id: sel.snapshot,
        })
      : null,
  );

  const txAvailable = Boolean(txSummary.data && !txSummary.error);
  const allObs: Observation[] = useMemo(() => (profile.data ? Object.values(profile.data.data).flat() : []), [profile.data]);
  const pick = (code: string, cat = "") => allObs.find((o) => o.metric_code === code && o.category === cat);

  const txCards = [
    pick("property_recorded_sales"),
    pick("property_median_sale_price"),
    pick("property_median_price_per_sqft"),
    pick("property_turnover_rate"),
    pick("hmda_purchase_originations"),
    pick("hmda_purchase_origination_growth"),
    pick("hmda_median_loan_amount"),
    pick("hmda_median_applicant_income"),
    pick("hmda_owner_occupied_share"),
    pick("fhfa_hpi_po_sa", "quarterly") ?? pick("fhfa_hpi_at_nsa", "quarterly"),
    pick("fhfa_hpi_county_annual_change"),
    pick("uad_median_appraised_value", "purchase"),
    pick("uad_appraisal_count", "purchase"),
    pick("uad_contract_to_appraised_ratio", "purchase"),
    pick("uad_appraised_below_contract_share", "purchase"),
    pick("fhfa_conforming_loan_limit"),
    pick("fhfa_conforming_loan_limit_4unit"),
    pick("nmdb_avg_origination_property_value", "all"),
    pick("nmdb_avg_origination_amount", "all"),
    pick("nmdb_avg_origination_rate", "purchase"),
    pick("nmdb_first_time_buyer_share", "purchase"),
    pick("nmdb_share_30_89_days_past_due"),
    pick("nmdb_share_90_plus_days_past_due"),
    pick("cfpb_mortgages_30_89_days_delinquent_pct"),
    pick("cfpb_mortgages_90_plus_days_delinquent_pct"),
    pick("acs_median_home_value"),
  ].filter((o): o is Observation => !!o);

  const summaryFlags = (txSummary.data?.data.quality_flags ?? []).map(flagText).filter((f): f is string => !!f);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Property Transaction &amp; Price Activity Intelligence</h1>
          <p className="text-xs text-ink-2">
            Distinguishing authorized recorded residential deed sale prices across approved public jurisdictions from sampled mortgage stats (NMDB/CFPB), HMDA originations, UAD appraisals, and repeat-sales HPI.
          </p>
        </div>
        <span className={`rounded border px-2 py-0.5 text-xs font-semibold ${txAvailable ? "border-good/50 bg-good-soft text-good" : "border-warn/50 bg-warn-soft text-warn"}`}>
          {txAvailable ? "Recorded Deed Summary Active" : "Recorded Deed Prices Unavailable"}
        </span>
      </div>

      <Notice kind="warning" title="Strict Price & Transaction Semantics">
        <strong>Assessed values, UAD appraisals, NMDB/CFPB 5%-sampled mortgage figures (<code>not_sale_price</code>), asking prices, and ACS owner estimates are never treated as recorded sale prices.</strong>{" "}
        Approved recorded sale statistics cover 13 public jurisdiction groups across 12 states + D.C. (<strong>full history</strong>: Adams CO, D.C., Cook IL, IL PTAX-203 excl. Cook, Allegheny PA, CT, NYC;{" "}
        <strong>rolling window</strong>: King WA; <strong>roll year / latest-sale-only</strong>: FL, MD, MA, MN, NJ) after cleaning duplicates,
        nominal transfers (&lt; $1,000), non-market deeds, and multi-parcel sales; individual rows stay local (<code>403 records_not_served</code>).
      </Notice>

      {sel.asOf && (
        <Notice kind="warning" title={`Historical as-of limit active (${sel.asOf}) — Summary Endpoint Limitation`}>
          <code>/api/v1/transactions/summary</code> does not filter by <code>available_from</code> and reflects snapshot-current clean totals. Area profile
          cards below obey strict <code>as_of={sel.asOf}</code> filtering (V12 assigns retrieval-date <code>available_from</code> to property &amp; FEMA
          series, e.g. FL Dec 3, 2026 and other rolls Dec 7–8, 2026, excluding them only before their retrieval date).
        </Notice>
      )}

      {((summaryTargetType === "state" && summaryTargetId === "09") ||
        (summaryTargetType === "county" && (summaryTargetId ?? "").startsWith("09")) ||
        (summaryTargetType === "tract" && (summaryTargetId ?? "").startsWith("09"))) && (
        <Notice kind="info" title="Connecticut Identifier Safeguard: Event Key vs. Synthetic Parcel ID">
          CT OPM records have unique transaction keys (<code>town|listyear|serialnumber</code>), but synthetic <code>parcel_id</code> values (
          <code>listyear-serial</code>) omit town and collide across towns inside planning regions (<code>09110–09190</code>). Aggregate statistics dedup
          within <code>jurisdiction</code> (town), and synthetic IDs are never linked as persistent property parcels.
        </Notice>
      )}

      <div className="panel p-4 space-y-3">
        <GeoBreadcrumbs geoType={activeGeo.type} geoId={activeGeo.id} geoName={allObs[0]?.geo_name} />
        <div className="flex flex-wrap items-end gap-3 pt-1">
          <GeoSearch
            snapshot={sel.snapshot}
            label="Select geography"
            onSelect={(h) => {
              setTractGeoId("");
              sel.update({ geo: `${h.geo_type}:${h.geo_id}` });
            }}
          />
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Optional 11-Digit Tract Override
            <input
              type="text"
              inputMode="numeric"
              maxLength={11}
              placeholder="e.g. 24031700100"
              className="control-input w-44 tabular"
              value={tractGeoId}
              onChange={(e) => setTractGeoId(e.target.value.replace(/[^\d]/g, "").slice(0, 11))}
            />
          </label>
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Property Type (Unsupported Breakdown)
            <select className="control-input" value="" disabled aria-label="Property type fixed to all residential">
              <option value="">All residential sales only</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Sale Date Since
            <input type="date" className="control-input" value={minDate} onChange={(e) => setMinDate(e.target.value)} disabled={!summaryTargetType} />
          </label>
          <label className="flex items-center gap-1.5 pb-1 text-xs text-ink-2">
            <input type="checkbox" checked readOnly disabled />
            Arms-length market sales only (locked)
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-2 pt-1">
          <span>Approved recorded-sale jurisdictions:</span>
          {[
            ["county:08001", "Adams CO (08001)"],
            ["county:11001", "Washington D.C. (11001)"],
            ["county:12086", "Miami-Dade FL (12086)"],
            ["county:24031", "Montgomery MD (24031)"],
            ["county:34013", "Essex NJ (34013)"],
            ["county:36061", "Manhattan NYC (36061)"],
            ["county:48453", "Travis TX (HMDA/UAD only)"],
          ].map(([gk, lbl]) => (
            <button
              key={gk}
              type="button"
              className="btn-terminal py-0.5 text-[11px]"
              onClick={() => {
                setTractGeoId("");
                sel.update({ geo: gk });
              }}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {/* Recorded Deed Transaction Panel (Live for approved V9 jurisdictions, explicit unavailable state otherwise) */}
      <section className="panel p-4 space-y-3" aria-label="Recorded deed transactions">
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
          <h2 className="panel-title">Recorded Deed Sale Prices &amp; Transfer Volume</h2>
          <Link href={sel.href("/parcels/")} className="text-xs text-accent underline">
            Inspect Parcel Coverage &amp; Cleaning Funnel →
          </Link>
        </div>

        {!summaryTargetType ? (
          <Notice kind="info" title="Recorded-sale summary requires state, county, or tract">
            <code>/api/v1/transactions/summary</code> serves state, county, and tract aggregates only (never metros or nation). Select a county, state, or enter an 11-digit Census tract above.
          </Notice>
        ) : txAvailable && txSummary.data ? (
          <div className="space-y-4">
            {txSummary.data.data.small_sample_warning && (
              <Notice kind="warning" title="Minimum sample-size gate (< 30 qualifying sales)">
                Fewer than 30 usable single-parcel non-nominal sales in this window (`below_display_threshold`); median, quartiles, total volume, and price/sqft are suppressed to avoid small-sample composition distortion.
              </Notice>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-2">
              <span>
                Area: <code>{summaryTargetType}:{summaryTargetId}</code> · Latest year: <strong className="text-ink">{txSummary.data.data.period_label ?? "None in window"}</strong>
                {txSummary.data.data.release_id && <> · Release <code>{txSummary.data.data.release_id}</code></>}
              </span>
              {txSummary.data.data.metrics && (
                <button
                  type="button"
                  className="btn-terminal py-0.5 text-xs"
                  onClick={() => {
                    const metricEntries = Object.entries(txSummary.data!.data.metrics ?? {});
                    const flatRows: (string | number | null)[][] = [];
                    for (const [mCode, pts] of metricEntries) {
                      for (const p of pts) {
                        flatRows.push([
                          summaryTargetType,
                          summaryTargetId,
                          mCode,
                          p.period_label,
                          p.value,
                          p.unit,
                          p.missing_reason,
                          p.quality_flags.join(";"),
                          p.release_id,
                        ]);
                      }
                    }
                    downloadCsv(
                      `transactions-${summaryTargetType}-${summaryTargetId}-${txSummary.data!.snapshot_id}.csv`,
                      buildCsv(
                        ["geo_type", "geo_id", "metric_code", "period_label", "value", "unit", "missing_reason", "quality_flags", "release_id"],
                        flatRows,
                        {
                          snapshotId: txSummary.data!.snapshot_id,
                          asOf: sel.asOf ? `UNFILTERED (requested as_of=${sel.asOf})` : null,
                          disclaimer: sel.asOf ? "transactions_summary_ignores_as_of" : "clean_single_parcel_residential_deeds",
                          attribution: txSummary.data!.attribution,
                        },
                      ),
                    );
                  }}
                >
                  Export Recorded Sales CSV
                </button>
              )}
            </div>

            {summaryFlags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {summaryFlags.map((f) => (
                  <span key={f} className="rounded border border-line bg-surface-2 px-2 py-0.5 text-[11px] text-ink-2">
                    {f}
                  </span>
                ))}
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="kpi-tile">
                <p className="kpi-label">Median Recorded Sale Price</p>
                <p className="kpi-value">{formatValue(txSummary.data.data.median_sale_price_usd, "USD")}</p>
                <p className="text-[11px] text-ink-2">
                  IQR: {formatValue(txSummary.data.data.p25_sale_price_usd, "USD")} – {formatValue(txSummary.data.data.p75_sale_price_usd, "USD")}
                </p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Usable Residential Sales</p>
                <p className="kpi-value">{txSummary.data.data.transaction_count.toLocaleString()}</p>
                <p className="text-[11px] text-ink-2">Arms-length: {txSummary.data.data.arms_length_count?.toLocaleString() ?? "Unclassified in roll"}</p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Median Price / Sq Ft</p>
                <p className="kpi-value">{formatValue(txSummary.data.data.median_price_per_sqft, "USD per sqft")}</p>
                <p className="text-[11px] text-ink-2">Where roll building area exists</p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Total Sales Volume</p>
                <p className="kpi-value">{formatValue(txSummary.data.data.total_volume_usd, "USD")}</p>
                <p className="text-[11px] text-ink-2">Single-parcel cleaned deeds</p>
              </div>
            </div>

            {txSummary.data.data.metrics && (
              <div className="overflow-x-auto max-h-80">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Metric</th>
                      <th scope="col">Year</th>
                      <th scope="col" className="num">Value</th>
                      <th scope="col">Quality Flags</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(txSummary.data.data.metrics).flatMap(([code, pts]) =>
                      pts.map((p) => (
                        <tr key={`${code}-${p.period_label}-${p.geo_vintage}`}>
                          <td className="font-medium text-xs">{metrics.name(code)}</td>
                          <td className="tabular text-xs">{p.period_label}</td>
                          <td className="num tabular text-xs">{formatValue(p.value, p.unit)}</td>
                          <td className="text-[11px] text-ink-2">
                            {p.missing_reason ? `Suppressed (${p.missing_reason})` : p.quality_flags.map((f) => flagText(f) ?? f).join(" · ")}
                          </td>
                        </tr>
                      )),
                    )}
                  </tbody>
                </table>
              </div>
            )}

            <QualityNotice notes={txSummary.data.notes} attribution={txSummary.data.attribution} snapshotId={txSummary.data.snapshot_id} />
          </div>
        ) : (
          <div className="rounded border border-line bg-surface-2 p-3 text-xs text-ink-2 space-y-1.5">
            <p className="font-semibold text-ink">Recorded Deed Sale-Price Datasets Not Currently Ingested</p>
            <p>
              {txSummary.error?.status === 404
                ? `No recorded-sale statistics in this snapshot for ${summaryTargetType}:${summaryTargetId} (outside integrated jurisdictions D.C., FL, MD, NJ, NYC, or < 30 qualifying sales).`
                : txSummary.error?.status === 409
                  ? "This backend snapshot was built without property transaction tables (transform v9+ required)."
                  : "Recorded county deed prices are served only for approved open-data jurisdictions under Decision N3; no commercial nationwide deed feed is enabled."}
            </p>
            <p>
              <strong>Authorized Proxy Coverage Active Below:</strong> HMDA purchase mortgage originations, FHFA repeat-sales House Price Indexes, and
              FHFA UAD appraisal aggregates.
            </p>
          </div>
        )}
      </section>

      {/* Live Authorized HMDA + FHFA + UAD Transaction Context */}
      <section className="space-y-3" aria-label="Authorized mortgage origination and repeat-sales indicators">
        <h2 className="panel-title">
          Authorized Mortgage Origination, Appraisal &amp; Repeat-Sales Telemetry ({GEO_TYPE_LABEL[activeGeo.type]} {activeGeo.id})
        </h2>
        <Async state={profile} empty="No origination, UAD, or HPI data in this snapshot for the selected geography.">
          {(env) => (
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {txCards.map((o) => (
                  <MetricCard key={`${o.metric_code}-${o.category}`} obs={o} name={metrics.name(o.metric_code)} caveat={metrics.byCode[o.metric_code]?.caveat} />
                ))}
              </div>
              <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
            </div>
          )}
        </Async>
      </section>

      {/* Regional Purchase Volume Benchmark */}
      <section className="panel overflow-hidden">
        <div className="panel-header">
          <h2 className="panel-title">HMDA Purchase Origination Volume Leaders (Authorized Mortgage Loans Only)</h2>
        </div>
        <Async state={hmdaRankings}>
          {(env) => (
            <div className="overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col" className="num">Rank</th>
                    <th scope="col">Geography</th>
                    <th scope="col" className="num">Purchase Loans</th>
                    <th scope="col">Period</th>
                  </tr>
                </thead>
                <tbody>
                  {env.data.rows.map((r) => (
                    <tr key={r.geo_id}>
                      <td className="num">{r.rank}</td>
                      <td>
                        <Link href={sel.href("/explore/", { geo: `${env.data.geo_type}:${r.geo_id}` })} className="text-accent underline">
                          {r.name ?? r.geo_id}
                        </Link>
                      </td>
                      <td className="num">{formatValue(r.value, r.unit)}</td>
                      <td>{r.period_label}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Async>
      </section>

      <PropertyArchitecturePanel defaultTab="semantics" />
    </div>
  );
}
