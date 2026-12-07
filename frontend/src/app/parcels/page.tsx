"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoSearch } from "@/components/GeoSearch";
import { MetricCard } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { VirtualTable } from "@/components/VirtualTable";
import { US_STATE_NAMES } from "@/lib/geoHierarchy";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, Observation, ParcelRecord, Profile, PropertyStatusResponse } from "@/types/api";

const PARCEL_ROLL_METRICS = [
  "property_residential_parcels",
  "property_median_assessed_value",
  "property_median_year_built",
  "property_median_building_sqft",
];

export default function ParcelExplorerPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const activeGeo = sel.geo && (sel.geo.type === "county" || sel.geo.type === "state") ? sel.geo : { type: "county" as const, id: "11001" };

  const [parcelQuery, setParcelQuery] = useState("");
  const [stateFips, setStateFips] = useState("12");
  const [countyFilter, setCountyFilter] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState<string | null>(null);
  const [selectedParcel, setSelectedParcel] = useState<ParcelRecord | null>(null);

  // V9 aggregate parcel & cleaning status endpoint (safe 409 property_not_built before V9)
  const statusProbe = useApi<Envelope<PropertyStatusResponse>>(
    apiUrl("/parcels/status", { snapshot_id: sel.snapshot }),
  );
  const recordsServed = statusProbe.data?.data.records_served === true;

  // Query individual /parcels/search ONLY when records_served=true OR explicitly submitted by user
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

  const areaProfile = useApi<Envelope<Profile>>(
    apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}/profile`, sel.apiParams),
  );

  const rollCards: Observation[] = useMemo(() => {
    if (!areaProfile.data) return [];
    const flat = Object.values(areaProfile.data.data).flat();
    return PARCEL_ROLL_METRICS.map((code) => flat.find((o) => o.metric_code === code && o.category === "")).filter(
      (o): o is Observation => !!o,
    );
  }, [areaProfile.data]);

  const jurisdictions = statusProbe.data?.data.jurisdictions ?? [];
  const parcelsActive = Boolean(statusProbe.data && !statusProbe.error && jurisdictions.length > 0);
  const counties = statusProbe.data?.data.counties ?? [];
  const filteredCounties = useMemo(() => {
    const q = countyFilter.trim().toLowerCase();
    return counties.filter((c) => !q || c.county_fips.includes(q) || (c.name ?? "").toLowerCase().includes(q));
  }, [counties, countyFilter]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Parcel &amp; Property Characteristics Explorer</h1>
          <p className="text-xs text-ink-2">
            Authorized public assessor rolls, jurisdiction cleaning counts, property characteristics, and strict PII redaction.
          </p>
        </div>
        <span
          className={`rounded border px-2 py-0.5 text-xs font-semibold ${
            parcelsActive ? "border-good/50 bg-good-soft text-good" : "border-warn/50 bg-warn-soft text-warn"
          }`}
        >
          {parcelsActive ? `Authorized Parcel Rolls Active (${jurisdictions.length} Jurisdictions)` : "Parcel Data Unavailable (Budget & License Gate)"}
        </span>
      </div>

      <Notice kind="warning" title="Privacy, Assessed-vs-Sale Distinction & Storage-Budget Guardrails">
        <strong>Owner names, mailing addresses, phone numbers, and sensitive personal records are never displayed or stored.</strong>{" "}
        <strong>Assessed values are property tax bases — never recorded sale prices.</strong> Under aggregate research mode (
        <code>serve_records: false</code>), record-level rows stay local (<code>/api/v1/parcels/search</code> returns{" "}
        <code>403 records_not_served</code>) and only jurisdictional parcel characteristics and cleaning provenance are served.
      </Notice>

      {sel.asOf && (
        <Notice kind="warning" title={`Historical as-of limit active (${sel.asOf}) — Roll Status Limitation`}>
          <code>/api/v1/parcels/status</code> reports snapshot-level jurisdiction and county roll counts without <code>available_from</code> filtering. Assessor
          roll profile cards below obey strict <code>as_of={sel.asOf}</code> cutoffs and withhold series lacking verified source publication dates.
        </Notice>
      )}

      {selectedParcel && (
        <div className="panel px-3 py-2">
          <GeoBreadcrumbs
            geoType="parcel"
            geoId={selectedParcel.parcel_id}
            geoName={`Parcel ${selectedParcel.parcel_id} (${selectedParcel.jurisdiction_name})`}
          />
        </div>
      )}

      {/* Search Form (Disabled when backend reports aggregate-only 403 mode) */}
      <section className="panel p-4 space-y-3" aria-label="Parcel search">
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (parcelQuery.trim()) setSubmittedQuery(parcelQuery.trim());
          }}
        >
          <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Jurisdiction / State Scope
            <select className="control-input max-w-full min-w-0" value={stateFips} onChange={(e) => setStateFips(e.target.value)}>
              {Object.entries(US_STATE_NAMES)
                .sort((a, b) => a[1].localeCompare(b[1]))
                .map(([fips, name]) => (
                  <option key={fips} value={fips}>
                    {name} ({fips})
                  </option>
                ))}
            </select>
          </label>
          <label className="flex w-full max-w-xs min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Assessor Parcel ID (APN) {parcelsActive && !recordsServed ? "(Local-Only / 403)" : ""}
            <input
              type="search"
              placeholder={parcelsActive && !recordsServed ? "Record lookup disabled (serve_records=false)" : "Enter parcel identifier…"}
              className="control-input w-full min-w-0"
              value={parcelQuery}
              disabled={parcelsActive && !recordsServed}
              onChange={(e) => setParcelQuery(e.target.value)}
            />
          </label>
          <button
            type="submit"
            className="btn-terminal border-accent bg-accent-soft font-semibold"
            disabled={!parcelQuery.trim() || (parcelsActive && !recordsServed)}
          >
            Search Parcels
          </button>
        </form>

        {searchRes.error && (
          <Notice kind="info" title={`Parcel row endpoint status: ${searchRes.error.status}`}>
            <code>{searchRes.error.code ?? "records_not_served"}</code>: {searchRes.error.message}
          </Notice>
        )}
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
            No parcel dataset is loaded in the active backend snapshot. The frontend parcel adapter (<code>PropertyStatusResponse</code> &amp;{" "}
            <code>ParcelRecord</code> contracts) is ready to plug into staged jurisdiction sources without modifying UI components:
          </p>
          <div className="grid gap-3 md:grid-cols-3">
            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="font-semibold text-ink">Integrated V9 Jurisdictions ($0 Open Data)</p>
              <p className="text-ink-2">
                Washington D.C. OTR CAMA, Florida DOR (67 counties), Maryland SDAT, New Jersey MOD-IV, and NYC DCP PLUTO + DOF sales (Decision N3; PII
                stripped at ingestion).
              </p>
            </div>
            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="font-semibold text-ink">Next Verified Public Candidates ($0)</p>
              <p className="text-ink-2">
                Cook County IL (2.7M sales), Allegheny County PA (CC0, 509k sales), MassGIS Level 3 (2.56M parcels), Philadelphia OPA (583k rows),
                King County WA, Twin Cities MN.
              </p>
            </div>
            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="font-semibold text-ink">Commercial Adapters (Gated D2 / N2)</p>
              <p className="text-ink-2">
                Regrid and ATTOM property/deed feeds remain gated outside the $0 licensing tier; adapters are isolated and never implied as complete
                national coverage.
              </p>
            </div>
          </div>
        </section>
      ) : (
        <Async state={statusProbe}>
          {(env) => (
            <div className="space-y-5">
              {/* Jurisdiction Cleaning Funnel & Parcel Roll Counts */}
              <section className="panel overflow-hidden" aria-label="Integrated parcel and transaction jurisdictions">
                <div className="panel-header">
                  <div>
                    <h2 className="panel-title">Integrated Jurisdictions &amp; Record Cleaning Funnel</h2>
                    <p className="text-[11px] text-ink-2">
                      Counts of assessor parcels alongside sales read, usable residential sales kept, and non-market/nominal/multi-parcel exclusions.
                    </p>
                  </div>
                  <span className="font-mono text-xs text-ink-2">Snapshot {env.snapshot_id}</span>
                </div>
                <div className="overflow-x-auto">
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Jurisdiction (State FIPS)</th>
                        <th scope="col" className="num">Parcels</th>
                        <th scope="col" className="num">Input Sales</th>
                        <th scope="col" className="num">Usable Res. Sales</th>
                        <th scope="col" className="num">Excl. Nominal / Non-Mkt</th>
                        <th scope="col" className="num">Excl. Multi-Parcel</th>
                        <th scope="col">Retrieved</th>
                      </tr>
                    </thead>
                    <tbody>
                      {env.data.jurisdictions.map((j) => (
                        <tr key={j.group}>
                          <td className="font-medium">
                            {j.name} <span className="font-mono text-[11px] text-ink-2">({j.fips ?? j.group})</span>
                          </td>
                          <td className="num tabular">{(j.parcel_count ?? 0).toLocaleString()}</td>
                          <td className="num tabular">{(j.input_sales ?? 0).toLocaleString()}</td>
                          <td className="num tabular font-semibold">{(j.usable_residential ?? j.usable ?? 0).toLocaleString()}</td>
                          <td className="num tabular text-ink-2">
                            {((j.excluded_nominal_price ?? 0) + (j.excluded_non_market ?? 0)).toLocaleString()}
                          </td>
                          <td className="num tabular text-ink-2">{(j.excluded_multi_parcel ?? 0).toLocaleString()}</td>
                          <td className="text-xs text-ink-2">{j.effective_date ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              {/* Selected County / State Parcel Roll Characteristics */}
              <section className="panel p-4 space-y-3" aria-label="Selected area parcel roll metrics">
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <h2 className="panel-title">Area Parcel Roll Statistics ({activeGeo.type}:{activeGeo.id})</h2>
                    <p className="text-xs text-ink-2">
                      Assessed values, residential parcel counts, year built, and building area from integrated rolls (separate from recorded sales).
                    </p>
                  </div>
                  <GeoSearch
                    snapshot={sel.snapshot}
                    geoTypes={["state", "county"]}
                    label="Switch county / state"
                    onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })}
                  />
                </div>
                {rollCards.length > 0 ? (
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    {rollCards.map((o) => (
                      <MetricCard key={o.metric_code} obs={o} name={metrics.name(o.metric_code)} caveat={metrics.byCode[o.metric_code]?.caveat} />
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-ink-2">
                    Select a county or state inside DC (<code>11001</code>), FL, MD, NJ, or NYC (<code>36061</code>) to inspect parcel roll aggregates.
                  </p>
                )}
              </section>

              {/* County Parcel & Sales Coverage Table */}
              <section className="panel overflow-hidden" aria-label="County parcel coverage">
                <div className="panel-header">
                  <h2 className="panel-title">Integrated County Roll &amp; Transaction Coverage ({filteredCounties.length} Counties)</h2>
                  <input
                    type="search"
                    placeholder="Filter counties…"
                    aria-label="Filter integrated counties"
                    className="control-input w-56 py-1 text-xs"
                    value={countyFilter}
                    onChange={(e) => setCountyFilter(e.target.value)}
                  />
                </div>
                <VirtualTable
                  rows={filteredCounties}
                  rowKey={(r) => r.county_fips}
                  maxHeight={360}
                  columns={[
                    {
                      key: "county",
                      header: "County",
                      render: (r) => (
                        <Link href={sel.href("/transactions/", { geo: `county:${r.county_fips}` })} className="text-accent underline text-xs font-medium">
                          {r.name ?? r.county_fips} <span className="font-mono text-[10px] text-ink-2">({r.county_fips})</span>
                        </Link>
                      ),
                    },
                    { key: "parcels", header: "Res. Parcels", className: "num", render: (r) => r.residential_parcels.toLocaleString() },
                    { key: "usable", header: "Usable Res. Sales", className: "num", render: (r) => r.residential_sales_usable.toLocaleString() },
                    {
                      key: "span",
                      header: "Sale Span",
                      render: (r) => <span className="font-mono text-[11px]">{r.first_sale ?? "—"} – {r.last_sale ?? "—"}</span>,
                    },
                    { key: "hist", header: "History Model", render: (r) => <span className="text-xs text-ink-2">{r.history ?? "—"}</span> },
                  ]}
                />
              </section>

              {/* Approved Source Provenance, Terms Quotes & Open Issues */}
              <section className="panel overflow-hidden" aria-label="Approved source terms and provenance">
                <div className="panel-header">
                  <h2 className="panel-title">Approved Property Sources, Terms &amp; Open Limitations</h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Source ID</th>
                        <th scope="col">Jurisdiction &amp; Cat</th>
                        <th scope="col">Attribution / Terms Quote</th>
                        <th scope="col">Open Issues &amp; Gate</th>
                      </tr>
                    </thead>
                    <tbody>
                      {env.data.sources.map((s) => (
                        <tr key={s.source_id}>
                          <td className="font-mono text-xs">{s.source_id}</td>
                          <td className="text-xs">
                            {s.jurisdiction}
                            <span className="block text-[10px] text-ink-2">Category {s.category} · {s.decision}</span>
                          </td>
                          <td className="text-xs text-ink-2">
                            {s.attribution}
                            {s.terms_quote && <span className="block italic text-[11px] mt-0.5">&ldquo;{s.terms_quote}&rdquo;</span>}
                            {s.terms_url && (
                              <a href={s.terms_url} target="_blank" rel="noopener" className="text-accent underline block mt-0.5">
                                Source terms →
                              </a>
                            )}
                          </td>
                          <td className="text-xs text-ink-2">{s.open_issue ?? s.terms_note ?? "Approved aggregate-only (serve_records=false)"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="p-3">
                  <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                </div>
              </section>
            </div>
          )}
        </Async>
      )}
    </div>
  );
}
