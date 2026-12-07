"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoBreadcrumbs } from "@/components/GeoBreadcrumbs";
import { GeoSearch } from "@/components/GeoSearch";
import { LineChart } from "@/components/LineChart";
import { MetricCard } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatObservationValue, productName } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeographyHit, Observation, Profile, Series } from "@/types/api";

const ZCTA_METRICS = [
  "acs_population",
  "acs_households",
  "acs_median_household_income",
  "acs_median_home_value",
  "acs_median_gross_rent",
  "acs_median_real_estate_taxes",
  "acs_homeownership_rate",
  "acs_renter_occupied_units",
  "acs_vacancy_rate",
  "acs_price_to_income",
  "acs_owner_cost_burden_share",
  "acs_renter_cost_burden_share",
  "acs_moved_past_year_rate",
  "acs_housing_units",
  "fhfa_hpi_zip5_annual",
];

export default function ZctaIntelligencePage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const [zctaInput, setZctaInput] = useState(sel.get("zcta") ?? "");
  const [submittedZcta, setSubmittedZcta] = useState<string | null>(
    sel.get("zcta") && /^\d{5}$/.test(sel.get("zcta")!) ? sel.get("zcta") : null,
  );
  const [includeUnreliable, setIncludeUnreliable] = useState(false);

  // Live backend capability probe for ZCTA support
  const zctaCatalogProbe = useApi<Envelope<GeographyHit[]>>(
    apiUrl("/geographies", { geo_type: "zcta", q: submittedZcta ?? undefined, limit: 10, snapshot_id: sel.snapshot }),
  );
  const zctaSupported = Boolean(zctaCatalogProbe.data && zctaCatalogProbe.data.data.length > 0);

  const zctaProfile = useApi<Envelope<Profile>>(
    zctaSupported && submittedZcta ? apiUrl(`/geographies/zcta/${submittedZcta}/profile`, sel.apiParams) : null,
  );
  const zctaSeries = useApi<Envelope<Series>>(
    zctaSupported && submittedZcta
      ? apiUrl(`/geographies/zcta/${submittedZcta}/series`, { metric: "acs_median_home_value", ...sel.apiParams })
      : null,
  );

  // Regional benchmark fallback from active county/metro/state
  const benchmarkGeo = sel.geo ?? { type: "county" as const, id: "48453" };
  const benchmarkProfile = useApi<Envelope<Profile>>(
    apiUrl(`/geographies/${benchmarkGeo.type}/${benchmarkGeo.id}/profile`, sel.apiParams),
  );

  const zctaObs = useMemo(() => {
    if (!zctaProfile.data) return [];
    return Object.values(zctaProfile.data.data).flat();
  }, [zctaProfile.data]);

  const benchmarkObs = useMemo(() => {
    if (!benchmarkProfile.data) return [];
    return Object.values(benchmarkProfile.data.data).flat();
  }, [benchmarkProfile.data]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">ZIP / ZCTA Market Intelligence</h1>
          <p className="text-xs text-ink-2">
            5-digit Census ZIP Code Tabulation Area (ZCTA) housing, rent, affordability, and reliability-graded demographic research.
          </p>
        </div>
        <span className={`rounded border px-2 py-0.5 text-xs font-semibold ${zctaSupported ? "border-good/50 bg-good-soft text-good" : "border-warn/50 bg-warn-soft text-warn"}`}>
          {zctaSupported ? "ZCTA Layer Active" : "ZCTA Pending Backend (Decision 25)"}
        </span>
      </div>

      <Notice kind="warning" title="USPS Postal ZIP Codes vs. Census ZCTAs (Non-Nesting Disclosure)">
        <strong>ZIP codes are USPS mail delivery routes, not geographic areas.</strong> They change without notice, can represent a single building or
        PO Box, and have no official population boundary. <strong>ZCTAs (ZIP Code Tabulation Areas)</strong> are decennial Census block-based
        approximations (~33,772 areas nationwide, redrawn in 2020). ZCTAs cross county and state lines, are published only in ACS 5-year tables, and
        cannot be aggregated to counties. Never interpret a ZCTA metric as an exact postal delivery measurement.
      </Notice>

      {submittedZcta && (
        <div className="panel px-3 py-2">
          <GeoBreadcrumbs geoType="zcta" geoId={submittedZcta} geoName={`ZCTA ${submittedZcta} (approximates ZIP)`} geoVintage="zcta2020" />
        </div>
      )}

      {/* Search & Regional Benchmark Controls */}
      <section className="panel p-4 space-y-3" aria-label="ZCTA search and benchmark controls">
        <div className="flex flex-wrap items-end gap-3">
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const clean = zctaInput.trim();
              if (/^\d{5}$/.test(clean)) {
                setSubmittedZcta(clean);
                sel.update({ zcta: clean });
              }
            }}
          >
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              5-Digit ZCTA Lookup
              <input
                type="text"
                inputMode="numeric"
                pattern="\d{5}"
                maxLength={5}
                placeholder="e.g. 78701, 10001, 99501"
                className="control-input w-48 tabular"
                value={zctaInput}
                onChange={(e) => setZctaInput(e.target.value.replace(/[^\d]/g, "").slice(0, 5))}
              />
            </label>
            <button type="submit" className="btn-terminal border-accent bg-accent-soft font-semibold" disabled={!/^\d{5}$/.test(zctaInput)}>
              Inspect ZCTA
            </button>
          </form>

          <GeoSearch
            snapshot={sel.snapshot}
            label="Regional benchmark (county / metro / state)"
            onSelect={(h) => sel.update({ geo: `${h.geo_type}:${h.geo_id}` })}
          />

          <label className="flex items-center gap-1.5 pb-1 text-xs text-ink-2">
            <input type="checkbox" checked={includeUnreliable} onChange={(e) => setIncludeUnreliable(e.target.checked)} />
            Show CV &gt; 30% unreliable estimates
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-2">
          <span>Sample ZCTAs across regions:</span>
          {[
            ["99501", "Anchorage AK (99501)"],
            ["96815", "Honolulu HI (96815)"],
            ["78701", "Austin TX (78701)"],
            ["10001", "New York NY (10001)"],
            ["33139", "Miami Beach FL (33139)"],
          ].map(([code, lbl]) => (
            <button
              key={code}
              type="button"
              className="btn-terminal py-0.5 text-[11px]"
              onClick={() => {
                setZctaInput(code);
                setSubmittedZcta(code);
                sel.update({ zcta: code });
              }}
            >
              {lbl}
            </button>
          ))}
        </div>
      </section>

      {/* Live Backend ZCTA Status / Results */}
      {!zctaSupported ? (
        <section className="panel p-4 space-y-3" aria-label="ZCTA backend readiness">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-2">
            <h2 className="panel-title">ZCTA Ingestion Status &amp; Storage Plan</h2>
            <Link href={sel.href("/coverage/")} className="text-xs text-accent underline">
              View Nationwide Coverage Matrix →
            </Link>
          </div>
          <p className="text-xs text-ink-2">
            The active snapshot does not yet publish <code>geo_type=&quot;zcta&quot;</code> observations (<code>/api/v1/geographies?geo_type=zcta</code>{" "}
            currently rejects or returns 0 rows pending Owner Decision 25). Under our 20 GiB storage budget, ACS 5-year ZCTA summary-level rows
            (33,772 areas, ~150 MB selective-column Parquet) and FHFA ZIP5 HPI (~30 MB Parquet) fit cleanly once backend ingestion is enabled.
          </p>
          <div className="grid gap-3 md:grid-cols-2 text-xs">
            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="font-semibold text-ink">Indicators Ready in ZCTA Schema</p>
              <p className="text-ink-2">
                ACS 5-year: Population, Households, Income, Home Value, Gross Rent (<code>$3,500+</code> cap-aware), Real Estate Taxes (
                <code>$10,000+</code> cap-aware), Homeownership, Vacancy, Price/Income, Cost Burden, Mobility, plus FHFA ZIP5 HPI &amp; HUD SAFMR.
              </p>
            </div>
            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="font-semibold text-ink">Active Regional Benchmark ({benchmarkGeo.type}:{benchmarkGeo.id})</p>
              <p className="text-ink-2">
                While ZCTA ingestion is pending, inspect the regional benchmark below or open{" "}
                <Link className="text-accent underline" href={sel.href("/explore/", { geo: `${benchmarkGeo.type}:${benchmarkGeo.id}` })}>
                  full market profile
                </Link>
                .
              </p>
            </div>
          </div>

          {benchmarkObs.length > 0 && (
            <div className="overflow-x-auto pt-2">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Benchmark Indicator ({benchmarkGeo.type}:{benchmarkGeo.id})</th>
                    <th scope="col" className="num">Value</th>
                    <th scope="col">Period</th>
                    <th scope="col">Product</th>
                  </tr>
                </thead>
                <tbody>
                  {ZCTA_METRICS.map((code) => {
                    const o = benchmarkObs.find((x) => x.metric_code === code && x.category === "");
                    if (!o) return null;
                    return (
                      <tr key={code}>
                        <td>{metrics.name(code)}</td>
                        <td className="num">{formatObservationValue(o.value, o.unit, o.quality_flags, code)}</td>
                        <td>{o.period_label}</td>
                        <td>{productName(o.product)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : (
        <Async state={zctaProfile} empty="Select a 5-digit ZCTA above to inspect ACS 5-year estimates and reliability grades.">
          {(env) => {
            const rows: Observation[] = ZCTA_METRICS.map((c) => zctaObs.find((o) => o.metric_code === c && o.category === "")).filter(
              (o): o is Observation => !!o,
            );
            const shown = includeUnreliable ? rows : rows.filter((o) => !o.quality_flags.includes("cv:unreliable"));
            const suppressedCount = rows.length - shown.length;
            return (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="text-ink-2">
                    Showing {shown.length} indicators for ZCTA <code>{submittedZcta}</code>
                    {suppressedCount > 0 && ` (${suppressedCount} hidden with CV > 30%)`}.
                  </span>
                  <button
                    type="button"
                    className="btn-terminal"
                    onClick={() => {
                      const csv = buildCsv(
                        ["zcta", "metric_code", "metric_name", "value", "moe", "unit", "period", "release_id"],
                        shown.map((o) => [submittedZcta, o.metric_code, metrics.name(o.metric_code), o.value, o.moe, o.unit, o.period_label, o.release_id]),
                        { snapshotId: env.snapshot_id, asOf: env.available_as_of, disclaimer: "zcta_approximates_usps_zip", attribution: env.attribution },
                      );
                      downloadCsv(`zcta-${submittedZcta}-${env.snapshot_id}.csv`, csv);
                    }}
                  >
                    Export ZCTA CSV
                  </button>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {shown.map((o) => (
                    <MetricCard key={o.metric_code} obs={o} name={metrics.name(o.metric_code)} caveat={metrics.byCode[o.metric_code]?.caveat} />
                  ))}
                </div>

                {zctaSeries.data && (
                  <section className="panel p-3">
                    <h2 className="panel-title mb-2">Historical Home Value Trend (ZCTA {submittedZcta})</h2>
                    <LineChart
                      segments={zctaSeries.data.data.segments}
                      unit={zctaSeries.data.data.segments[0]?.unit ?? "USD"}
                      title={`Median Home Value (ZCTA ${submittedZcta})`}
                    />
                  </section>
                )}
                <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            );
          }}
        </Async>
      )}
    </div>
  );
}
