"use client";

import Link from "next/link";
import { useState } from "react";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { Notice } from "@/components/QualityNotice";
import { formatValue } from "@/lib/format";
import { US_STATE_NAMES } from "@/lib/geoHierarchy";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, ParcelRecord } from "@/types/api";

export default function ParcelExplorerPage() {
  const sel = useSelection();
  const [parcelQuery, setParcelQuery] = useState("");
  const [stateFips, setStateFips] = useState("12");
  const [submittedQuery, setSubmittedQuery] = useState<string | null>(null);
  const [selectedParcel, setSelectedParcel] = useState<ParcelRecord | null>(null);

  // Modular adapter for jurisdiction-scoped parcel endpoints (never loads nationwide parcel dumps)
  const searchRes = useApi<Envelope<ParcelRecord[]>>(
    submittedQuery
      ? apiUrl("/parcels/search", {
          q: submittedQuery,
          state: stateFips,
          limit: 25,
          ...sel.apiParams,
        })
      : null,
  );
  const statusProbe = useApi<Envelope<{ jurisdictions: { fips: string; name: string; parcel_count: number; effective_date: string }[] }>>(
    apiUrl("/parcels/status", { snapshot_id: sel.snapshot }),
  );
  const parcelsActive = Boolean(statusProbe.data && !statusProbe.error && statusProbe.data.data.jurisdictions.length > 0);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Parcel &amp; Property Characteristics Explorer</h1>
          <p className="text-xs text-ink-2">
            Jurisdiction-modular parcel lookup with source provenance, effective dates, assessed values, and strict PII redaction.
          </p>
        </div>
        <span className={`rounded border px-2 py-0.5 text-xs font-semibold ${parcelsActive ? "border-good/50 bg-good-soft text-good" : "border-warn/50 bg-warn-soft text-warn"}`}>
          {parcelsActive ? "Staged Parcel Adapter Active" : "Parcel Data Unavailable (Budget & License Gate)"}
        </span>
      </div>

      <Notice kind="warning" title="Privacy, Coverage & Storage-Budget Guardrails">
        <strong>Owner names, mailing addresses, phone numbers, and sensitive personal records are never displayed or stored.</strong> Nationwide
        parcel bulk downloads (Regrid 156M+ parcels, ATTOM 158M+ properties; 50–300+ GiB raw, $25k+/yr) exceed both the $0 licensing tier and
        the 20 GiB persistent storage budget. This explorer operates strictly with authorized, staged single-jurisdiction datasets when available and
        never implies complete national parcel coverage.
      </Notice>

      {selectedParcel && (
        <div className="panel px-3 py-2">
          <GeoBreadcrumbs
            geoType="parcel"
            geoId={selectedParcel.parcel_id}
            geoName={`Parcel ${selectedParcel.parcel_id} (${selectedParcel.jurisdiction_name})`}
          />
        </div>
      )}

      {/* Search Form */}
      <section className="panel p-4 space-y-3" aria-label="Parcel search">
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (parcelQuery.trim()) setSubmittedQuery(parcelQuery.trim());
          }}
        >
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Jurisdiction / State Scope
            <select className="control-input" value={stateFips} onChange={(e) => setStateFips(e.target.value)}>
              {Object.entries(US_STATE_NAMES)
                .sort((a, b) => a[1].localeCompare(b[1]))
                .map(([fips, name]) => (
                  <option key={fips} value={fips}>
                    {name} ({fips})
                  </option>
                ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Assessor Parcel ID (APN) or Situs Prefix
            <input
              type="search"
              placeholder="Enter parcel identifier…"
              className="control-input w-64"
              value={parcelQuery}
              onChange={(e) => setParcelQuery(e.target.value)}
            />
          </label>
          <button type="submit" className="btn-terminal border-accent bg-accent-soft font-semibold" disabled={!parcelQuery.trim()}>
            Search Parcels
          </button>
        </form>
      </section>

      {!parcelsActive ? (
        <section className="panel p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
            <h2 className="panel-title">Modular Parcel Adapter &amp; Staged Jurisdiction Plan</h2>
            <Link href={sel.href("/coverage/")} className="text-accent underline">
              Coverage &amp; Storage Registry →
            </Link>
          </div>
          <p className="text-ink-2">
            No parcel dataset is loaded in the active backend snapshot. The frontend parcel adapter (<code>ParcelRecord</code> contract) is ready to
            plug into staged jurisdiction sources without modifying UI components:
          </p>
          <div className="grid gap-3 md:grid-cols-3">
            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="font-semibold text-ink">Staged State / Metro Open Data ($0)</p>
              <p className="text-ink-2">
                Florida DOR (NAL/SDF/GIS, Ch. 119 public domain, ~6–12 GiB raw staged), NYC PLUTO + Rolling Sales (&lt;300 MB), NYS GIS tax parcels,
                TX TNRIS. Requires stripping PII owner fields prior to Parquet output.
              </p>
            </div>
            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="font-semibold text-ink">Regrid Schema v16+ Adapter</p>
              <p className="text-ink-2">
                Supports standardized parcel polygon geometry, land area, building area, year built, use code, and tax assessments via tile/API
                queries once a paid enterprise license is cleared.
              </p>
            </div>
            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="font-semibold text-ink">ATTOM Property &amp; Deed Adapter</p>
              <p className="text-ink-2">
                Supports APN/address property characteristics, assessed taxes, and recorded sale history via authenticated REST API without storing bulk
                multi-hundred-GB dumps locally.
              </p>
            </div>
          </div>
        </section>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
          <section className="panel overflow-hidden">
            <div className="panel-header">
              <h2 className="panel-title">Authorized Jurisdictions &amp; Results</h2>
            </div>
            {searchRes.data ? (
              <div className="overflow-x-auto">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Parcel ID</th>
                      <th scope="col">Jurisdiction</th>
                      <th scope="col">Class</th>
                      <th scope="col" className="num">Assessed</th>
                      <th scope="col">Effective</th>
                    </tr>
                  </thead>
                  <tbody>
                    {searchRes.data.data.map((p) => (
                      <tr key={`${p.jurisdiction_fips}-${p.parcel_id}`}>
                        <td>
                          <button type="button" className="font-mono text-xs text-accent underline" onClick={() => setSelectedParcel(p)}>
                            {p.parcel_id}
                          </button>
                        </td>
                        <td className="text-xs">{p.jurisdiction_name}</td>
                        <td className="text-xs">{p.property_class ?? "—"}</td>
                        <td className="num">{formatValue(p.assessed_value_usd, "USD")}</td>
                        <td className="text-xs text-ink-2">{p.effective_date ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="p-4 text-xs text-ink-2">Search by APN or situs prefix within an authorized jurisdiction.</p>
            )}
          </section>

          <section className="panel p-4 space-y-2 text-xs">
            <h2 className="panel-title border-b border-line pb-2">Selected Parcel Record (Non-PII)</h2>
            {selectedParcel ? (
              <dl className="space-y-1.5">
                <div className="flex justify-between"><dt className="text-ink-2">Parcel ID</dt><dd className="font-mono">{selectedParcel.parcel_id}</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Jurisdiction</dt><dd>{selectedParcel.jurisdiction_name} ({selectedParcel.jurisdiction_fips})</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Land Area</dt><dd className="tabular">{selectedParcel.land_area_sqft?.toLocaleString() ?? "—"} sq ft</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Building Area</dt><dd className="tabular">{selectedParcel.building_area_sqft?.toLocaleString() ?? "—"} sq ft</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Year Built</dt><dd className="tabular">{selectedParcel.year_built ?? "—"}</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Property Class</dt><dd>{selectedParcel.property_class ?? "—"}</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Assessed Value (Not Sale Price)</dt><dd className="tabular">{formatValue(selectedParcel.assessed_value_usd, "USD")}</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Property Taxes</dt><dd className="tabular">{formatValue(selectedParcel.tax_amount_usd, "USD")}</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Last Recorded Sale</dt><dd className="tabular">{selectedParcel.last_sale_date ? `${selectedParcel.last_sale_date} · ${formatValue(selectedParcel.last_sale_price_usd, "USD")}` : "Unavailable"}</dd></div>
                <div className="flex justify-between"><dt className="text-ink-2">Source Provenance</dt><dd>{selectedParcel.source_id} (eff. {selectedParcel.effective_date ?? "unknown"})</dd></div>
              </dl>
            ) : (
              <p className="text-ink-2">Select a parcel from search results to inspect attributes and provenance.</p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
