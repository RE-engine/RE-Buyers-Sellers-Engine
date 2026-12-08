"use client";

import Link from "next/link";
import { useMemo } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { MetricCard } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { NATIONWIDE_SOURCE_REGISTRY } from "@/lib/nationwideCatalog";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { DataQualityResponse, Envelope, Observation, Profile, Series } from "@/types/api";

const LISTING_CODES = [
  "rdc_active_listing_count",
  "rdc_new_listing_count",
  "rdc_pending_listing_count",
  "rdc_median_days_on_market",
  "rdc_price_reduced_share",
  "rdc_median_listing_price",
  "rdc_pending_ratio",
];

export default function ListingsIntelligencePage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const activeGeo = sel.geo ?? { type: "metro" as const, id: "12420" };

  const quality = useApi<Envelope<DataQualityResponse>>(apiUrl("/data/quality", { snapshot_id: sel.snapshot }));
  const profile = useApi<Envelope<Profile>>(apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}/profile`, sel.apiParams));

  const listingMetrics = useMemo(
    () => metrics.list.filter((m) => LISTING_CODES.includes(m.metric_code) || m.source === "realtor_inventory"),
    [metrics.list],
  );
  const liveListingMetrics = listingMetrics.filter((m) => m.observations > 0 && m.status !== "blocked_pending_owner_decision");
  const isListingDataActive = liveListingMetrics.length > 0;

  const activeTrend = useApi<Envelope<Series>>(
    isListingDataActive
      ? apiUrl(`/geographies/${activeGeo.type}/${activeGeo.id}/series`, { metric: "rdc_active_listing_count", ...sel.apiParams })
      : null,
  );

  const allObs: Observation[] = useMemo(() => (profile.data ? Object.values(profile.data.data).flat() : []), [profile.data]);
  const pick = (code: string) => allObs.find((o) => o.metric_code === code);
  const proxyCards = [
    pick("bps_units_total"),
    pick("bps_units_single_family"),
    pick("acs_vacancy_rate"),
    pick("acs_moved_past_year_rate"),
    pick("hmda_purchase_originations"),
  ].filter((o): o is Observation => !!o);

  const listingProviders = NATIONWIDE_SOURCE_REGISTRY.filter(
    (s) => s.domain === "Inventory & Listings" || s.sourceId === "zillow_research",
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Housing Inventory &amp; Listing Intelligence</h1>
          <p className="text-xs text-ink-2">
            Aggregate active/new/pending listings, days on market, price reductions, and months of supply — strictly gated by provider licensing.
          </p>
        </div>
        <span className={`rounded border px-2 py-0.5 text-xs font-semibold ${isListingDataActive ? "border-good/50 bg-good-soft text-good" : "border-warn/50 bg-warn-soft text-warn"}`}>
          {isListingDataActive ? "Authorized Listing Feed Active" : "Blocked Pending Owner / License Clearance"}
        </span>
      </div>

      <Notice kind="warning" title="Licensing Gate Active — No Fabricated Listings or Bypassed Terms">
        <strong>Individual property listings are never fabricated or scraped.</strong> In this snapshot, all 7 catalogued listing metrics (
        <code>rdc_*</code>) remain blocked pending Owner Decision 18 and written permission from Move, Inc. (Realtor.com). Redfin Data Center is
        explicitly non-commercial only, Zillow commercial embedding requires a Bridge Interactive agreement, and MLS feeds require regional RESO Web
        API contracts.
      </Notice>

      <div className="panel p-4 space-y-3">
        <GeoBreadcrumbs geoType={activeGeo.type} geoId={activeGeo.id} geoName={allObs[0]?.geo_name} />
        <GeoSearch snapshot={sel.snapshot} label="Inspect market context" onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })} />
      </div>

      {isListingDataActive ? (
        <section className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {LISTING_CODES.map((code) => {
              const o = pick(code);
              return o ? <MetricCard key={code} obs={o} name={metrics.name(code)} caveat={metrics.byCode[code]?.caveat} /> : null;
            })}
          </div>
          {activeTrend.data && (
            <section className="panel p-3">
              <h2 className="panel-title mb-2">Historical Active Inventory Trend</h2>
              <LineChart segments={activeTrend.data.data.segments} unit="count" title="Active listing count" />
            </section>
          )}
        </section>
      ) : (
        <section className="panel overflow-hidden" aria-label="Catalogued listing metrics and restrictions">
          <div className="panel-header">
            <h2 className="panel-title">Catalogued Aggregate Listing Metrics (Awaiting Decision 18)</h2>
            <Link href={sel.href("/coverage/")} className="text-xs text-accent underline">
              View Coverage Matrix →
            </Link>
          </div>
          <div className="overflow-x-auto">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Metric Code</th>
                  <th scope="col">Indicator</th>
                  <th scope="col">Unit</th>
                  <th scope="col">Status</th>
                  <th scope="col" className="num">Observations</th>
                </tr>
              </thead>
              <tbody>
                {LISTING_CODES.map((code) => {
                  const def = metrics.byCode[code];
                  const restrictedInfo = quality.data?.data.restricted.metrics.find((m) => m.metric_code === code);
                  return (
                    <tr key={code}>
                      <td className="font-mono text-xs">{code}</td>
                      <td>{def?.name ?? code.replaceAll("_", " ")}</td>
                      <td className="text-xs text-ink-2">{def?.unit ?? "—"}</td>
                      <td>
                        <span className="rounded border border-warn/50 bg-warn-soft px-1.5 py-0.5 text-[10px] font-semibold text-warn">
                          {restrictedInfo?.reason ?? def?.status?.replaceAll("_", " ") ?? "blocked pending owner decision"}
                        </span>
                      </td>
                      <td className="num">{def?.observations ?? 0}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Provider Licensing Breakdown */}
      <section className="panel overflow-hidden" aria-label="Listing provider licensing verification">
        <div className="panel-header">
          <h2 className="panel-title">Independent Provider Licensing Status (Listings &amp; MLS)</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Provider</th>
                <th scope="col">Coverage</th>
                <th scope="col">Licensing &amp; Commercial Reality</th>
                <th scope="col">Required Action</th>
              </tr>
            </thead>
            <tbody>
              {listingProviders.map((p) => (
                <tr key={p.sourceId}>
                  <td className="font-medium">{p.name}</td>
                  <td className="text-xs text-ink-2">{p.geographicCoverage}</td>
                  <td className="text-xs text-ink-2">{p.licensingSummary}</td>
                  <td className="text-xs">{p.credentialImpact}</td>
                </tr>
              ))}
              <tr>
                <td className="font-medium">RESO Web API (Bridge Interactive / CoreLogic Trestle)</td>
                <td className="text-xs text-ink-2">~500+ regional MLSs</td>
                <td className="text-xs text-ink-2">Requires per-MLS IDX/VOW/commercial analytics licensing agreements and broker/vendor credentials.</td>
                <td className="text-xs">Outside $0 budget; aggregate UI adapter ready.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      {/* Authorized Supply & Turnover Proxies Active Today */}
      <section className="space-y-3" aria-label="Authorized supply proxies">
        <h2 className="panel-title">Authorized Supply, Vacancy &amp; Turnover Proxies Active Today</h2>
        <Async state={profile}>
          {(env) => (
            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                {proxyCards.map((o) => (
                  <MetricCard key={o.metric_code} obs={o} name={metrics.name(o.metric_code)} caveat={metrics.byCode[o.metric_code]?.caveat} />
                ))}
              </div>
              <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
            </div>
          )}
        </Async>
      </section>
    </div>
  );
}
