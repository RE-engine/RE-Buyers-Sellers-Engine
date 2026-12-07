"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoSearch } from "@/components/GeoSearch";
import { MetricCard } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatValue, GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, Observation, Profile, PropertyTransactionRecord, PropertyTransactionSummary, Rankings } from "@/types/api";

export default function PropertyTransactionsPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const activeGeo = sel.geo ?? { type: "county" as const, id: "48453" };

  const [propertyType, setPropertyType] = useState("");
  const [armsLengthOnly, setArmsLengthOnly] = useState(true);
  const [minDate, setMinDate] = useState("2022-01-01");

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

  // Forward-compatible adapter for recorded deed / sale-price endpoints if enabled by backend
  const txSummary = useApi<Envelope<PropertyTransactionSummary>>(
    apiUrl("/transactions/summary", {
      geo_type: activeGeo.type,
      geo_id: activeGeo.id,
      property_type: propertyType || null,
      arms_length: armsLengthOnly ? true : null,
      since: minDate || null,
      ...sel.apiParams,
    }),
  );
  const txRecords = useApi<Envelope<PropertyTransactionRecord[]>>(
    apiUrl("/transactions", {
      geo_type: activeGeo.type,
      geo_id: activeGeo.id,
      property_type: propertyType || null,
      arms_length: armsLengthOnly ? true : null,
      since: minDate || null,
      limit: 50,
      ...sel.apiParams,
    }),
  );

  const txAvailable = Boolean(txSummary.data && !txSummary.error);
  const allObs: Observation[] = useMemo(() => (profile.data ? Object.values(profile.data.data).flat() : []), [profile.data]);
  const pick = (code: string, cat = "") => allObs.find((o) => o.metric_code === code && o.category === cat);

  const txCards = [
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
    pick("acs_median_home_value"),
  ].filter((o): o is Observation => !!o);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Property Transaction &amp; Price Activity Intelligence</h1>
          <p className="text-xs text-ink-2">
            Separating authorized mortgage-financed purchase originations &amp; repeat-sales HPI from recorded deed sale-price datasets.
          </p>
        </div>
        <span className={`rounded border px-2 py-0.5 text-xs font-semibold ${txAvailable ? "border-good/50 bg-good-soft text-good" : "border-warn/50 bg-warn-soft text-warn"}`}>
          {txAvailable ? "Deed Transactions Active" : "Recorded Deed Prices Unavailable"}
        </span>
      </div>

      <Notice kind="warning" title="Strict Price & Transaction Semantics">
        <strong>Assessed values, appraised values (UAD), asking prices, and ACS owner estimates are never treated as recorded sale prices.</strong>{" "}
        Currently available nationwide metrics measure <strong>HMDA mortgage-financed home-purchase originations</strong> (excluding cash sales),{" "}
        <strong>FHFA repeat-sales HPI</strong> (<code>index_not_price</code>), and <strong>FHFA UAD appraisal aggregates</strong> (
        <code>appraised_value_not_sale_price</code>). Recorded county deed transfer endpoints stay closed (<code>404</code>) where no source is
        authorized under N2/N3.
      </Notice>

      <div className="panel p-4 space-y-3">
        <GeoBreadcrumbs geoType={activeGeo.type} geoId={activeGeo.id} geoName={allObs[0]?.geo_name} />
        <div className="flex flex-wrap items-end gap-3 pt-1">
          <GeoSearch
            snapshot={sel.snapshot}
            label="Select geography"
            onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })}
          />
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Property Type (Deed Adapter)
            <select className="control-input" value={propertyType} onChange={(e) => setPropertyType(e.target.value)} disabled={!txAvailable}>
              <option value="">All residential</option>
              <option value="single_family">Single-family</option>
              <option value="condo">Condominium</option>
              <option value="multifamily">2–4 unit residential</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Sale Date Since
            <input type="date" className="control-input" value={minDate} onChange={(e) => setMinDate(e.target.value)} disabled={!txAvailable} />
          </label>
          <label className="flex items-center gap-1.5 pb-1 text-xs text-ink-2">
            <input type="checkbox" checked={armsLengthOnly} onChange={(e) => setArmsLengthOnly(e.target.checked)} disabled={!txAvailable} />
            Arms-length market sales only
          </label>
        </div>
      </div>

      {/* Recorded Deed Transaction Panel (Live if backend enabled, explicit unavailable state otherwise) */}
      <section className="panel p-4 space-y-3" aria-label="Recorded deed transactions">
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
          <h2 className="panel-title">Recorded Deed Sale Prices &amp; Transfer Volume</h2>
          <Link href={sel.href("/coverage/")} className="text-xs text-accent underline">
            Check source licensing &amp; storage budget →
          </Link>
        </div>
        {txAvailable && txSummary.data ? (
          <div className="space-y-3">
            {txSummary.data.data.small_sample_warning && (
              <Notice kind="warning" title="Minimum sample-size warning">
                Fewer than 30 arms-length transactions observed in this filter window; median sale price and price/sqft may reflect composition noise.
              </Notice>
            )}
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="kpi-tile">
                <p className="kpi-label">Median Recorded Sale Price</p>
                <p className="kpi-value">{formatValue(txSummary.data.data.median_sale_price_usd, "USD")}</p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Recorded Transactions</p>
                <p className="kpi-value">{txSummary.data.data.transaction_count.toLocaleString()}</p>
                <p className="text-[11px] text-ink-2">Arms-length: {txSummary.data.data.arms_length_count?.toLocaleString() ?? "Unclassified"}</p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Median Price / Sq Ft</p>
                <p className="kpi-value">{formatValue(txSummary.data.data.median_price_per_sqft, "USD")}</p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Total Sales Volume</p>
                <p className="kpi-value">{formatValue(txSummary.data.data.total_volume_usd, "USD")}</p>
              </div>
            </div>
            {txRecords.data && txRecords.data.data.length > 0 && (
              <div className="space-y-2">
                <div className="flex justify-end">
                  <button
                    type="button"
                    className="btn-terminal text-xs"
                    onClick={() => {
                      const recs = txRecords.data!.data;
                      downloadCsv(
                        `transactions-${activeGeo.type}-${activeGeo.id}.csv`,
                        buildCsv(
                          ["transaction_id", "sale_date", "recorded_price_usd", "price_per_sqft", "property_type", "arms_length", "transaction_class", "source_id"],
                          recs.map((r) => [r.transaction_id, r.sale_date, r.recorded_price_usd, r.price_per_sqft, r.property_type, r.arms_length, r.transaction_class, r.source_id]),
                          { snapshotId: txRecords.data!.snapshot_id, attribution: txRecords.data!.attribution },
                        ),
                      );
                    }}
                  >
                    Export Transactions CSV
                  </button>
                </div>
                <div className="overflow-x-auto max-h-80">
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Sale Date</th>
                        <th scope="col" className="num">Recorded Price</th>
                        <th scope="col" className="num">Price / Sq Ft</th>
                        <th scope="col">Property Type</th>
                        <th scope="col">Classification</th>
                        <th scope="col">Source</th>
                      </tr>
                    </thead>
                    <tbody>
                      {txRecords.data.data.map((r) => (
                        <tr key={r.transaction_id}>
                          <td className="tabular">{r.sale_date}</td>
                          <td className="num">{formatValue(r.recorded_price_usd, "USD")}</td>
                          <td className="num">{formatValue(r.price_per_sqft, "USD")}</td>
                          <td>{r.property_type}</td>
                          <td>{r.arms_length === true ? "Arms-length" : r.arms_length === false ? "Non-arms-length" : r.transaction_class}</td>
                          <td className="text-xs text-ink-2">{r.source_id}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="rounded border border-line bg-surface-2 p-3 text-xs text-ink-2 space-y-1.5">
            <p className="font-semibold text-ink">Recorded Deed Sale-Price Datasets Not Currently Ingested</p>
            <p>
              No national $0 commercially licensed deed-price dataset exists (Redfin Data Center is non-commercial only; ATTOM/CoreLogic require paid
              enterprise licenses; state/county recorder files like Florida DOR SDF require staged jurisdiction-by-jurisdiction ingestion under the 20 GiB
              storage budget).
            </p>
            <p>
              <strong>Authorized Proxy Coverage Active Below:</strong> HMDA 2024 nationwide purchase mortgage originations (3,223 counties, 392 metros) and
              FHFA repeat-sales House Price Indexes.
            </p>
          </div>
        )}
      </section>

      {/* Live Authorized HMDA + FHFA Transaction Context */}
      <section className="space-y-3" aria-label="Authorized mortgage origination and repeat-sales indicators">
        <h2 className="panel-title">
          Authorized Mortgage Origination &amp; Repeat-Sales Telemetry ({GEO_TYPE_LABEL[activeGeo.type]} {activeGeo.id})
        </h2>
        <Async state={profile} empty="No origination or HPI data in this snapshot for the selected geography.">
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
    </div>
  );
}
