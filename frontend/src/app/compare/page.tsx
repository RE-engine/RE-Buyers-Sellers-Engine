"use client";

import { useEffect, useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { CompareResult, MAX, parseGeoList } from "@/components/CompareResult";
import { buildCsv, downloadCsv } from "@/lib/export";
import { defaultCategoryForMetric, formatValue, FREQUENCY_OPTIONS_BY_METRIC, GEO_TYPE_LABEL } from "@/lib/format";
import { geoKey, parseGeo, useSelection } from "@/lib/selection";
import { useWorkspace } from "@/lib/workspace";
import { apiUrl, getJson, useApi } from "@/services/api";
import type { Comparison, Envelope, GeographyDetail, Observation, Profile } from "@/types/api";

const MATRIX_METRICS = [
  "acs_median_home_value",
  "acs_median_household_income",
  "acs_price_to_income",
  "acs_homeownership_rate",
  "acs_vacancy_rate",
  "demand_pressure",
  "bps_units_total",
  "irs_net_migration_rate_filer",
  "hmda_purchase_originations",
  "qcew_employment",
  "qcew_avg_annual_pay",
  "acs_owner_cost_burden_share",
  "acs_unemployment_rate",
] as const;

function GeoName({ g, snapshot }: { g: string; snapshot: string | null }) {
  const p = parseGeo(g)!;
  const d = useApi<Envelope<GeographyDetail>>(apiUrl(`/geographies/${p.type}/${p.id}`, { snapshot_id: snapshot }));
  return <>{d.data?.data.vintages[0]?.name ?? g}</>;
}

function MultiMetricMatrix({ geos }: { geos: string[] }) {
  const sel = useSelection();
  const metrics = useMetrics();
  const [profiles, setProfiles] = useState<Record<string, Observation[]>>({});

  useEffect(() => {
    const ctl = new AbortController();
    setProfiles({});
    Promise.all(
      geos.map(async (g) => {
        const p = parseGeo(g);
        if (!p) return [g, []] as const;
        try {
          const res = await getJson<Envelope<Profile>>(apiUrl(`/geographies/${p.type}/${p.id}/profile`, sel.apiParams), ctl.signal);
          return [g, Object.values(res.data).flat()] as const;
        } catch {
          return [g, []] as const;
        }
      }),
    ).then((entries) => {
      if (!ctl.signal.aborted) setProfiles(Object.fromEntries(entries));
    });
    return () => ctl.abort();
  }, [geos.join(","), sel.snapshot, sel.asOf]);

  const pickObs = (list: Observation[] | undefined, code: string) =>
    list?.find((o) => o.metric_code === code && o.category === "" && o.product === "acs1")
    ?? list?.find((o) => o.metric_code === code && o.category === "");

  if (Object.keys(profiles).length < geos.length) return null;

  return (
    <section className="panel overflow-hidden" aria-label="Multi-indicator benchmark matrix">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Multi-Indicator Side-by-Side Matrix</h2>
          <p className="text-[11px] text-ink-2">
            Descriptive overview from each market&apos;s latest available release (ACS 1-year preferred where published; use the primary table above for single-release significance tests).
          </p>
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">Indicator</th>
              {geos.map((g) => (
                <th key={g} scope="col" className="num">
                  <GeoName g={g} snapshot={sel.snapshot} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {MATRIX_METRICS.map((code) => (
              <tr key={code}>
                <th scope="row" className="!font-normal !normal-case !tracking-normal !text-ink">
                  {metrics.name(code)}
                </th>
                {geos.map((g) => {
                  const o = pickObs(profiles[g], code);
                  return (
                    <td key={g} className="num">
                      {o ? (
                        <>
                          <span>{formatValue(o.value, o.unit)}</span>
                          <span className="block text-[10px] text-ink-2">{o.period_label}</span>
                        </>
                      ) : (
                        <span className="text-ink-2">—</span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default function ComparePage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const ws = useWorkspace();
  const [saveLabel, setSaveLabel] = useState("");
  const saved = ws.state.savedComparisons;

  // Canonical form is ?geos=a,b,c. Links written in the API's form (?geo=a&geo=b&geo=c) are accepted too: without
  // this, the repeated geo parameter collapsed to the active market and the other markets were silently dropped.
  const repeated = sel.getAll("geo");
  const geos = parseGeoList(sel.get("geos") ?? (repeated.length > 1 ? repeated.join(",") : sel.geo ? geoKey(sel.geo) : null));
  useEffect(() => {
    if (!sel.get("geos") && repeated.length > 1 && geos.length > 1) sel.update({ geos: geos.join(","), geo: geos[0] });
  }, [repeated.join(","), geos.join(",")]);
  const metric = sel.get("metric") ?? "acs_homeownership_rate";
  const freqOptions = FREQUENCY_OPTIONS_BY_METRIC[metric] ?? null;
  const category = defaultCategoryForMetric(metric, sel.get("category"));
  const product = sel.get("product");
  const setGeos = (list: string[]) => sel.update({ geos: list.join(",") || null });
  const ready = geos.length >= 2;
  const cmp = useApi<Envelope<Comparison>>(
    ready ? apiUrl("/compare", { geo: geos, metric, category, product, ...sel.apiParams }) : null,
  );
  const options = metrics.list.filter((m) => m.observations > 0 && !m.metric_code.endsWith("_distribution"));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Side-by-Side Market Comparison</h1>
          <p className="text-xs text-ink-2">Compare 2 to 5 geographies on a single common release with 90% MOE significance testing and territorial-overlap guards.</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-ink-2">Historical replay:</span>
          {[
            [null, "Latest"],
            ["2026-01-01", "Jan 2026"],
            ["2025-01-01", "Jan 2025"],
            ["2024-01-01", "Jan 2024"],
          ].map(([dt, lbl]) => (
            <button
              key={lbl}
              type="button"
              onClick={() => sel.update({ as_of: dt })}
              className={`rounded border px-2 py-0.5 ${
                sel.asOf === dt ? "border-ink bg-ink text-white" : "border-line bg-surface text-ink-2 hover:border-ink hover:text-ink"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      <div className="panel p-3 space-y-3">
        <div className="flex flex-wrap items-end gap-3 min-w-0">
          {geos.length < MAX && (
            <GeoSearch
              snapshot={sel.snapshot}
              label={`Add a market (${geos.length}/${MAX})`}
              onSelect={(h) => setGeos([...geos, `${h.geo_type}:${h.geo_id}`].filter((g, i, a) => a.indexOf(g) === i))}
            />
          )}
          <label className="flex max-w-full min-w-0 flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Measure
            <select
              className="control-input max-w-[min(24rem,100%)]"
              value={metric}
              onChange={(e) => sel.update({ metric: e.target.value, category: null })}
            >
              {options.map((m) => (
                <option key={m.metric_code} value={m.metric_code}>
                  {m.name}
                </option>
              ))}
            </select>
          </label>
          {freqOptions && (
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              Frequency
              <select className="control-input" value={category} onChange={(e) => sel.update({ category: e.target.value })}>
                {freqOptions.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Product
            <select className="control-input" value={product ?? ""} onChange={(e) => sel.update({ product: e.target.value || null })}>
              <option value="">Latest common release</option>
              <option value="acs1">ACS 1-year</option>
              <option value="acs5">ACS 5-year</option>
            </select>
          </label>
          {cmp.data && (
            <button
              type="button"
              className="btn-terminal"
              onClick={() => {
                const env = cmp.data!;
                const csv = buildCsv(
                  ["geo_type", "geo_id", "name", "period", "value", "moe", "unit", "missing_reason", "release_id"],
                  env.data.values.map((v) => [v.geo_type, v.geo_id, v.geo_name, v.period_label, v.value, v.moe, v.unit, v.missing_reason, v.release_id]),
                  { snapshotId: env.snapshot_id, asOf: env.available_as_of, releaseId: env.data.release_id, attribution: env.attribution },
                );
                downloadCsv(`compare-${metric}-${env.data.release_id}.csv`, csv);
              }}
            >
              Export Comparison CSV
            </button>
          )}
        </div>
        <ul className="flex flex-wrap gap-2" aria-label="Selected markets">
          {geos.map((g) => (
            <li key={g} className="flex items-center gap-2 rounded border border-axis bg-surface-2 px-2.5 py-1 text-xs">
              <GeoName g={g} snapshot={sel.snapshot} />
              <span className="font-mono text-[10px] text-ink-2">{GEO_TYPE_LABEL[parseGeo(g)!.type]}</span>
              <button
                type="button"
                aria-label={`Remove ${g}`}
                className="text-ink-2 hover:text-critical"
                onClick={() => setGeos(geos.filter((x) => x !== g))}
              >
                ✕
              </button>
            </li>
          ))}
        </ul>

        {/* Saved Comparison Configurations */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-ink-2">Saved sets:</span>
            <button
              type="button"
              className="text-accent underline"
              onClick={() => sel.update({ geos: "metro:12420,metro:19100,metro:26420", metric: "acs_price_to_income" })}
            >
              TX Metros Affordability
            </button>
            {saved.map((item) => (
              <span key={item.id} className="inline-flex items-center gap-1 rounded border border-line bg-surface-2 px-2 py-0.5">
                <button
                  type="button"
                  className="text-accent underline"
                  onClick={() => sel.update({ geos: item.geos.join(","), metric: item.metric })}
                >
                  {item.label}
                </button>
                <button
                  type="button"
                  aria-label={`Delete saved comparison ${item.label}`}
                  className="text-ink-2 hover:text-critical"
                  onClick={() => ws.deleteComparison(item.id)}
                >
                  ✕
                </button>
              </span>
            ))}
          </div>
          {ready && (
            <form
              className="flex items-center gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                const lbl = saveLabel.trim() || `${geos.length} markets (${metrics.name(metric).slice(0, 18)})`;
                ws.saveComparison(lbl, geos, metric);
                setSaveLabel("");
              }}
            >
              <input
                type="text"
                placeholder="Save set name…"
                aria-label="Comparison set name"
                className="control-input w-36 py-1 text-xs"
                value={saveLabel}
                onChange={(e) => setSaveLabel(e.target.value)}
              />
              <button type="submit" className="btn-terminal py-1">
                Save set
              </button>
            </form>
          )}
        </div>
      </div>

      {!ready && <p className="text-sm text-ink-2">Add at least two markets (up to five) to compare them on one release.</p>}
      {ready && (
        <Async state={cmp} empty="No single release covers every selected market for this measure. Try ACS 5-year for small geographies, or remove a market.">
          {(env) => (
            <>
              <a
                className="btn-primary inline-block font-semibold"
                href={apiUrl("/compare/export.csv", {
                  geo: geos, metric, product: env.data.product, as_of: env.available_as_of, snapshot_id: env.snapshot_id,
                })}
                download
              >
                Export comparison values (CSV)
              </a>
              <CompareResult env={env} metricName={metrics.name(metric)} unit={metrics.byCode[metric]?.unit ?? ""} />
            </>
          )}
        </Async>
      )}
      {ready && <MultiMetricMatrix geos={geos} />}
    </div>
  );
}
