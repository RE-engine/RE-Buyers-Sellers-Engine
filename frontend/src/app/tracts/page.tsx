"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { MetricCard, ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { VirtualTable } from "@/components/VirtualTable";
import { formatMoe, formatObservationValue, reliabilityOf } from "@/lib/format";
import { US_STATE_NAMES } from "@/lib/geoHierarchy";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeographyHit, Profile } from "@/types/api";

const TRACT_METRICS = [
  "acs_population",
  "acs_households",
  "acs_median_household_income",
  "acs_median_home_value",
  "acs_median_gross_rent",
  "acs_homeownership_rate",
  "acs_vacancy_rate",
  "acs_price_to_income",
  "acs_owner_cost_burden_share",
  "acs_renter_cost_burden_share",
  "hmda_purchase_originations",
];

export default function CensusTractsPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const [stateFips, setStateFips] = useState(sel.geo?.type === "county" ? sel.geo.id.slice(0, 2) : sel.geo?.type === "state" ? sel.geo.id : "48");
  const [countyFips, setCountyFips] = useState(sel.geo?.type === "county" ? sel.geo.id : "");
  const [tractQuery, setTractQuery] = useState("");
  const [selectedTract, setSelectedTract] = useState<string | null>(null);
  const [showUnreliable, setShowUnreliable] = useState(false);

  const countiesInState = useApi<Envelope<GeographyHit[]>>(
    apiUrl("/geographies", { geo_type: "county", q: undefined, limit: 250, snapshot_id: sel.snapshot }),
  );
  const stateCounties = useMemo(
    () => (countiesInState.data?.data ?? []).filter((c) => c.geo_id.startsWith(stateFips)),
    [countiesInState.data, stateFips],
  );

  // Scoped tract query: never loads ~85,396 tracts nationwide at once
  const tractProbe = useApi<Envelope<GeographyHit[]>>(
    apiUrl("/geographies", {
      geo_type: "tract",
      q: tractQuery.trim() || countyFips || stateFips,
      limit: 100,
      snapshot_id: sel.snapshot,
    }),
  );
  const tractSupported = Boolean(tractProbe.data && tractProbe.data.data.length > 0);

  const tractProfile = useApi<Envelope<Profile>>(
    tractSupported && selectedTract ? apiUrl(`/geographies/tract/${selectedTract}/profile`, sel.apiParams) : null,
  );
  const countyProfile = useApi<Envelope<Profile>>(
    countyFips && /^\d{5}$/.test(countyFips) ? apiUrl(`/geographies/county/${countyFips}/profile`, sel.apiParams) : null,
  );

  const countyObs = useMemo(() => (countyProfile.data ? Object.values(countyProfile.data.data).flat() : []), [countyProfile.data]);
  const tractObs = useMemo(() => (tractProfile.data ? Object.values(tractProfile.data.data).flat() : []), [tractProfile.data]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Census Tract Small-Area Intelligence</h1>
          <p className="text-xs text-ink-2">
            County-scoped Census tract housing characteristics, tenure, affordability, and prominent MOE / CV statistical reliability grading.
          </p>
        </div>
        <span className={`rounded border px-2 py-0.5 text-xs font-semibold ${tractSupported ? "border-good/50 bg-good-soft text-good" : "border-warn/50 bg-warn-soft text-warn"}`}>
          {tractSupported ? "Tract Layer Active" : "Tracts Pending Backend (Decision 25)"}
        </span>
      </div>

      <Notice kind="warning" title="Small-Area Statistical Reliability & Fair-Housing Safeguards">
        <strong>Do not treat small-area ACS tract estimates as authoritative point values.</strong> Census tracts (~85,396 nationwide, redrawn each decade)
        are published in ACS 5-year tables only and frequently exhibit Coefficients of Variation (CV) above 30%. Values with <code>CV &gt; 30%</code> are
        hidden by default. Fair-housing guardrail: tract metrics are strictly aggregate housing indicators and must never be used for protected-class
        targeting, redlining, or discriminatory market steering.
      </Notice>

      {selectedTract && (
        <div className="panel px-3 py-2">
          <GeoBreadcrumbs geoType="tract" geoId={selectedTract} geoName={`Census Tract ${selectedTract}`} geoVintage="tract2020" />
        </div>
      )}

      {/* Scoped State -> County -> Tract Selector */}
      <section className="panel p-4 space-y-3" aria-label="Scoped tract search controls">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            1. State Scope (Never Nationwide Bulk)
            <select
              className="control-input"
              value={stateFips}
              onChange={(e) => {
                setStateFips(e.target.value);
                setCountyFips("");
                setSelectedTract(null);
              }}
            >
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
            2. County Context (Optional)
            <select
              className="control-input"
              value={countyFips}
              onChange={(e) => {
                setCountyFips(e.target.value);
                setSelectedTract(null);
              }}
            >
              <option value="">All counties in state</option>
              {stateCounties.map((c) => (
                <option key={c.geo_id} value={c.geo_id}>
                  {c.name ?? c.geo_id} ({c.geo_id})
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            3. Tract GEOID or Name Filter
            <input
              type="search"
              placeholder="11-digit GEOID or tract…"
              className="control-input tabular"
              value={tractQuery}
              onChange={(e) => setTractQuery(e.target.value)}
            />
          </label>

          <label className="flex items-center gap-2 pt-5 text-xs text-ink-2">
            <input type="checkbox" checked={showUnreliable} onChange={(e) => setShowUnreliable(e.target.checked)} />
            Show unreliable estimates (CV &gt; 30%)
          </label>
        </div>
      </section>

      {!tractSupported ? (
        <section className="panel p-4 space-y-3" aria-label="Tract ingestion status">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
            <h2 className="panel-title">Census Tract Readiness &amp; Storage Budget Compliance</h2>
            <Link href={sel.href("/coverage/")} className="text-xs text-accent underline">
              View Nationwide Coverage →
            </Link>
          </div>
          <p className="text-xs text-ink-2">
            The active backend snapshot does not yet ingest <code>geo_type=&quot;tract&quot;</code> rows (awaiting Owner Decision 25). When enabled,
            selective-column ACS 5-year tract Parquet (~250–450 MB) and HMDA tract aggregates (~150 MB/yr) fit within the 20 GiB persistent storage budget,
            and this UI fetches strictly by county/viewport rather than loading ~85,396 tracts into the browser at once.
          </p>
          {countyObs.length > 0 && (
            <div className="space-y-2 pt-2">
              <p className="text-xs font-semibold text-ink">Parent County Baseline ({countyFips})</p>
              <div className="overflow-x-auto">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Metric</th>
                      <th scope="col" className="num">Value</th>
                      <th scope="col" className="num">MOE (90%)</th>
                      <th scope="col">Reliability</th>
                    </tr>
                  </thead>
                  <tbody>
                    {TRACT_METRICS.map((code) => {
                      const o = countyObs.find((x) => x.metric_code === code && x.category === "");
                      if (!o) return null;
                      return (
                        <tr key={code}>
                          <td>{metrics.name(code)}</td>
                          <td className="num">{formatObservationValue(o.value, o.unit, o.quality_flags, code)}</td>
                          <td className="num">{formatMoe(o.moe, o.unit) ?? "—"}</td>
                          <td>
                            <ReliabilityBadge grade={reliabilityOf(o.quality_flags, o.value, o.moe)} />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
          <section className="panel overflow-hidden">
            <div className="panel-header">
              <h2 className="panel-title">Matched Tracts ({tractProbe.data?.data.length ?? 0})</h2>
            </div>
            <VirtualTable
              rows={tractProbe.data?.data ?? []}
              rowKey={(r) => `${r.geo_id}-${r.geo_vintage}`}
              maxHeight={440}
              columns={[
                {
                  key: "tract",
                  header: "Tract",
                  render: (r) => (
                    <button type="button" className="text-left text-accent underline text-xs" onClick={() => setSelectedTract(r.geo_id)}>
                      {r.name ?? r.geo_id}
                    </button>
                  ),
                },
                { key: "id", header: "GEOID", className: "font-mono text-[11px]", render: (r) => r.geo_id },
              ]}
            />
          </section>
          <section className="space-y-3">
            {selectedTract ? (
              <Async state={tractProfile} empty="No tract observations available.">
                {(env) => {
                  const rows = TRACT_METRICS.map((c) => tractObs.find((o) => o.metric_code === c && o.category === "")).filter(
                    (o): o is NonNullable<typeof o> => !!o,
                  );
                  const shown = showUnreliable ? rows : rows.filter((o) => reliabilityOf(o.quality_flags, o.value, o.moe) !== "unreliable");
                  return (
                    <div className="space-y-3">
                      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        {shown.map((o) => (
                          <MetricCard key={o.metric_code} obs={o} name={metrics.name(o.metric_code)} caveat={metrics.byCode[o.metric_code]?.caveat} />
                        ))}
                      </div>
                      <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                    </div>
                  );
                }}
              </Async>
            ) : (
              <p className="panel p-4 text-xs text-ink-2">Select a Census tract from the scoped list on the left.</p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
