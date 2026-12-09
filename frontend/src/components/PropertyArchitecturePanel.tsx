"use client";

import { useState } from "react";
import {
  FHFA_NATIONAL_MORTGAGE_SPECS,
  mergeLiveJurisdictions,
  PRICE_SEMANTICS_SPECTRUM,
} from "@/lib/propertyAdapters";
import type { PropertyStatusJurisdiction } from "@/types/api";

/**
 * Shared config-driven architecture panel used by /parcels and /transactions so
 * new state/county property adapters, price-semantics guardrails, and FHFA NMDB / CLL /
 * historical-vintage readiness scale without jurisdiction-specific UI rewrites.
 */
export function PropertyArchitecturePanel({
  liveJurisdictions = [],
  defaultTab = "jurisdictions",
}: {
  liveJurisdictions?: PropertyStatusJurisdiction[];
  defaultTab?: "jurisdictions" | "semantics" | "fhfa";
}) {
  const [tab, setTab] = useState<"jurisdictions" | "semantics" | "fhfa">(defaultTab);
  const rows = mergeLiveJurisdictions(liveJurisdictions);
  const liveCount = rows.filter((r) => r.live !== null).length;
  const preparedCount = rows.length - liveCount;

  return (
    <section className="panel overflow-hidden" aria-label="Scalable Property and Federal Housing Data Architecture">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Modular Jurisdiction Adapters, Price Semantics &amp; FHFA Readiness</h2>
          <p className="text-[11px] text-ink-2">
            Config-driven matrix merging {liveCount} live snapshot jurisdiction(s) and {preparedCount} prepared open-data adapter(s) without custom page code.
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5 text-xs" role="tablist" aria-label="Architecture views">
          {[
            ["jurisdictions", `Jurisdiction Adapters (${rows.length})`],
            ["semantics", "5-Way Price Semantics"],
            ["fhfa", "FHFA NMDB, Loan Limits & Vintages"],
          ].map(([key, label]) => {
            const active = tab === key;
            return (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={active}
                className={`rounded border px-2.5 py-1 text-xs font-medium ${
                  active ? "border-ink bg-ink text-white" : "border-line bg-surface text-ink-2 hover:border-ink hover:text-ink"
                }`}
                onClick={() => setTab(key as typeof tab)}
              >
                {label}
              </button>
            );
          })}
        </div>
      </div>

      {tab === "jurisdictions" && (
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Jurisdiction</th>
                <th scope="col">Status</th>
                <th scope="col">Coverage &amp; History Mode</th>
                <th scope="col" className="num">Usable Sales</th>
                <th scope="col">Price/SqFt &amp; Transfers</th>
                <th scope="col">Storage &amp; Provenance</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ spec, live }) => (
                <tr key={spec.id}>
                  <td className="text-xs font-medium">
                    {live?.name ?? spec.jurisdictionName}
                    <span className="block font-mono text-[10px] text-ink-2">
                      group: {live?.group ?? spec.id} · source: {spec.sourceProduct}
                    </span>
                  </td>
                  <td className="text-xs">
                    {live ? (
                      <span className="inline-block rounded border border-good/50 bg-good-soft px-1.5 py-0.5 text-[10px] font-semibold uppercase text-good">
                        Live in Snapshot
                      </span>
                    ) : (
                      <span className="inline-block rounded border border-axis bg-surface-2 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-ink-2">
                        Adapter Ready (V10+)
                      </span>
                    )}
                  </td>
                  <td className="text-xs text-ink-2">
                    <span className="text-ink">{spec.coverageScope}</span>
                    <span className="block text-[11px]">
                      Mode: {spec.deedHistoryMode.replaceAll("_", " ")}
                      {live?.effective_date ? ` · roll ${live.effective_date}` : ""}
                    </span>
                  </td>
                  <td className="num tabular text-xs">
                    {live ? (live.usable_residential ?? live.usable ?? 0).toLocaleString() : "Awaiting ingest"}
                    {live && (
                      <span className="block text-[10px] text-ink-2">
                        ({(live.parcels ?? live.parcel_count ?? 0).toLocaleString()} parcels)
                      </span>
                    )}
                  </td>
                  <td className="text-xs text-ink-2">
                    <span>{spec.hasSqftPpsf ? "$/sq ft available" : "No building sqft"}</span>
                    <span className="block text-[11px]">Arms-length: {spec.armsLengthClassification.replaceAll("_", " ")}</span>
                  </td>
                  <td className="text-xs text-ink-2 max-w-xs">
                    <span className="text-ink">{spec.storageEstimate}</span>
                    <span className="block text-[11px]">{spec.endpointNote}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "semantics" && (
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Price / Value Concept</th>
                <th scope="col">Representative Metric</th>
                <th scope="col">Valuation Basis</th>
                <th scope="col">Cash Buyer Inclusion</th>
                <th scope="col">Never Conflate With</th>
              </tr>
            </thead>
            <tbody>
              {PRICE_SEMANTICS_SPECTRUM.map((row) => (
                <tr key={row.concept}>
                  <td className="text-xs font-semibold text-ink">{row.concept}</td>
                  <td className="font-mono text-[11px] text-accent">{row.representativeMetric}</td>
                  <td className="text-xs text-ink-2">{row.valuationBasis}</td>
                  <td className="text-xs text-ink-2">{row.cashInclusion}</td>
                  <td className="text-xs text-warn">{row.neverConflateWith}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "fhfa" && (
        <div className="divide-y divide-line">
          {FHFA_NATIONAL_MORTGAGE_SPECS.map((item) => (
            <div key={item.id} className="p-3 space-y-1 text-xs">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="font-semibold text-ink">{item.program}</h3>
                <span className="font-mono text-[11px] text-ink-2">{item.geographyScope}</span>
              </div>
              <p className="text-ink-2">
                <strong className="text-ink">Series &amp; Indicators:</strong> {item.keySeries}
              </p>
              <p className="text-ink-2">
                <strong className="text-ink">Suppression &amp; Vintage Rules:</strong> {item.vintageAndSuppression}
              </p>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
