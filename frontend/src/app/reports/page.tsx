"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useMetrics } from "@/components/Async";
import { parseGeoList, MAX } from "@/components/CompareResult";
import { GeoSearch } from "@/components/GeoSearch";
import { ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv, downloadText, escapeHtml } from "@/lib/export";
import { formatDate, formatGrowth, formatMoe, formatObservationValue, formatValue, GEO_TYPE_LABEL, missingReasonText, productName, reliabilityOf, sourceName } from "@/lib/format";
import { geoKey, parseGeo, useSelection } from "@/lib/selection";
import { useWorkspace } from "@/lib/workspace";
import { apiUrl, getJson, useApi } from "@/services/api";
import type { Envelope, ForecastRecord, FreshnessData, GeographyDetail, Health, Observation, Profile, Series } from "@/types/api";
import type { ExpansionEventItem, ExpansionListResponse } from "@/types/intelligence";

interface SectionDef {
  id: string;
  label: string;
  metrics: string[];
}

const REPORT_SECTIONS: SectionDef[] = [
  {
    id: "buyer_seller",
    label: "Buyer & Seller Indicators",
    metrics: ["acs_median_home_value", "uad_median_appraised_value", "acs_homeownership_rate", "acs_vacancy_rate", "demand_pressure", "hmda_purchase_originations", "hmda_median_loan_amount"],
  },
  {
    id: "affordability",
    label: "Housing Affordability & Taxes",
    metrics: ["acs_median_household_income", "acs_price_to_income", "acs_median_owner_costs", "acs_owner_cost_burden_share", "acs_renter_cost_burden_share", "acs_median_real_estate_taxes", "hmda_median_applicant_income"],
  },
  {
    id: "rental",
    label: "Rental Market Indicators",
    metrics: ["acs_median_gross_rent", "acs_median_contract_rent", "acs_rental_vacancy_rate", "acs_renter_cost_burden_share", "acs_renter_occupied_units", "acs_vacancy_rate"],
  },
  {
    id: "migration",
    label: "Migration & Mobility",
    metrics: ["pep_net_migration", "irs_net_migration_rate_filer", "irs_net_migration_individuals", "acs_moved_past_year_rate", "acs_moved_from_different_state_rate"],
  },
  {
    id: "employment",
    label: "Employment & Income Base",
    metrics: ["qcew_employment", "qcew_avg_annual_pay", "bls_unemployment_rate", "acs_unemployment_rate"],
  },
  {
    id: "supply",
    label: "Housing Supply & Permits",
    metrics: ["bps_units_total", "bps_units_single_family", "bps_units_multifamily_5plus", "acs_housing_units", "acs_median_year_built", "housing_unit_growth_rate"],
  },
];

type MarketBundle = {
  geoKey: string;
  name: string;
  detail: GeographyDetail | null;
  profile: Observation[];
  forecasts: ForecastRecord[];
  fhfaSeries: Series | null;
  expEvents: ExpansionEventItem[] | null;
  expRestricted: boolean;
  attribution: string[];
  snapshotId: string;
};

function pickObs(list: Observation[], code: string): Observation | undefined {
  return (
    list.find((o) => o.metric_code === code && o.category === "" && o.product === "acs1") ??
    list.find((o) => o.metric_code === code && o.category === "") ??
    list.find((o) => o.metric_code === code && o.category === "purchase") ??
    list.find((o) => o.metric_code === code)
  );
}

export default function ReportsPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const ws = useWorkspace();

  const geos = parseGeoList(sel.get("geos") ?? (sel.geo ? geoKey(sel.geo) : "metro:12420"));
  const setGeos = (list: string[]) => sel.update({ geos: list.join(",") || null });

  const [enabledSections, setEnabledSections] = useState<string[]>([
    "buyer_seller",
    "affordability",
    "rental",
    "migration",
    "employment",
    "supply",
    "trends",
    "forecasts",
    "expansion",
    "freshness",
    "notes",
  ]);
  const [bundles, setBundles] = useState<Record<string, MarketBundle>>({});
  const [loading, setLoading] = useState(false);
  const [includeUnreliable, setIncludeUnreliable] = useState(false);

  const health = useApi<Health>(apiUrl("/health"));
  const freshness = useApi<Envelope<FreshnessData>>(apiUrl("/data/freshness", { snapshot_id: sel.snapshot }));

  useEffect(() => {
    const ctl = new AbortController();
    setLoading(true);
    Promise.all(
      geos.map(async (gk): Promise<[string, MarketBundle]> => {
        const p = parseGeo(gk)!;
        const [detRes, profRes, fcRes, serRes, expRes] = await Promise.allSettled([
          getJson<Envelope<GeographyDetail>>(apiUrl(`/geographies/${p.type}/${p.id}`, { snapshot_id: sel.snapshot }), ctl.signal),
          getJson<Envelope<Profile>>(apiUrl(`/geographies/${p.type}/${p.id}/profile`, sel.apiParams), ctl.signal),
          getJson<Envelope<ForecastRecord[]>>(apiUrl(`/geographies/${p.type}/${p.id}/forecasts`, sel.apiParams), ctl.signal),
          getJson<Envelope<Series>>(apiUrl(`/geographies/${p.type}/${p.id}/series`, { metric: "fhfa_hpi_po_sa", category: "quarterly", ...sel.apiParams }), ctl.signal),
          getJson<Envelope<ExpansionListResponse>>(
            apiUrl("/intelligence/expansion/events", { geo_type: p.type, geo_id: p.id, limit: 15, ...sel.apiParams }),
            ctl.signal,
          ),
        ]);
        const det = detRes.status === "fulfilled" ? detRes.value.data : null;
        const profEnv = profRes.status === "fulfilled" ? profRes.value : null;
        const profile = profEnv ? Object.values(profEnv.data).flat() : [];
        const forecasts = fcRes.status === "fulfilled" ? fcRes.value.data : [];
        const fhfaSeries = serRes.status === "fulfilled" ? serRes.value.data : null;
        const expEvents = expRes.status === "fulfilled" ? expRes.value.data.events : null;
        const expRestricted = expRes.status === "rejected";
        const attr = [...new Set([...(profEnv?.attribution ?? []), ...(fcRes.status === "fulfilled" ? fcRes.value.attribution : [])])];
        return [
          gk,
          {
            geoKey: gk,
            name: det?.vintages[0]?.name ?? gk,
            detail: det,
            profile,
            forecasts,
            fhfaSeries,
            expEvents,
            expRestricted,
            attribution: attr,
            snapshotId: profEnv?.snapshot_id ?? (detRes.status === "fulfilled" ? detRes.value.snapshot_id : ""),
          },
        ];
      }),
    ).then((entries) => {
      if (!ctl.signal.aborted) {
        setBundles(Object.fromEntries(entries));
        setLoading(false);
      }
    });
    return () => ctl.abort();
  }, [geos.join(","), sel.snapshot, sel.asOf]);

  const toggleSection = (id: string) => {
    setEnabledSections((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const snapId = sel.snapshot ?? health.data?.current_snapshot ?? Object.values(bundles).find((b) => b.snapshotId)?.snapshotId ?? "current";
  const allAttr = useMemo(() => [...new Set(Object.values(bundles).flatMap((b) => b.attribution))], [bundles]);

  const withheldUnreliableCount = useMemo(() => {
    let n = 0;
    const activeMetrics = REPORT_SECTIONS.filter((s) => enabledSections.includes(s.id)).flatMap((s) => s.metrics);
    for (const gk of geos) {
      const b = bundles[gk];
      if (!b) continue;
      for (const code of activeMetrics) {
        const obs = pickObs(b.profile, code);
        if (obs && reliabilityOf(obs.quality_flags, obs.value, obs.moe) === "unreliable") n += 1;
      }
    }
    return n;
  }, [bundles, enabledSections, geos]);

  const exportAllCsv = () => {
    const activeSectionMetrics = REPORT_SECTIONS.filter((s) => enabledSections.includes(s.id)).flatMap((s) =>
      s.metrics.map((m) => ({ section: s.label, metric: m })),
    );
    const rows: (string | number | null)[][] = [];
    for (const gk of geos) {
      const b = bundles[gk];
      if (!b) continue;
      for (const item of activeSectionMetrics) {
        const obs = pickObs(b.profile, item.metric);
        const grade = obs ? reliabilityOf(obs.quality_flags, obs.value, obs.moe) : null;
        const withheld = !includeUnreliable && grade === "unreliable";
        rows.push([
          b.geoKey,
          b.name,
          item.section,
          item.metric,
          metrics.name(item.metric),
          withheld ? null : (obs?.value ?? null),
          withheld ? "Withheld (CV > 30% unreliable)" : obs ? formatObservationValue(obs.value, obs.unit, obs.quality_flags, item.metric) : "",
          obs?.moe ?? null,
          obs?.unit ?? "",
          obs?.period_label ?? "",
          obs?.product ?? "",
          obs?.release_id ?? "",
          obs?.available_from ?? "",
          withheld ? "withheld_unreliable_cv_gt_30" : (obs?.missing_reason ?? (obs ? "" : "not_in_profile")),
          grade ?? "",
        ]);
      }
    }
    const csv = buildCsv(
      ["geo_key", "geo_name", "section", "metric_code", "metric_name", "value", "display_value", "moe", "unit", "period", "product", "release_id", "available_from", "missing_reason", "reliability"],
      rows,
      { snapshotId: snapId, asOf: sel.asOf, disclaimer: "reproducible_research_report_export", attribution: allAttr },
    );
    downloadCsv(`research-report-${geos.length}markets-${snapId}.csv`, csv);
  };

  const exportStandaloneHtml = () => {
    const activeSecs = REPORT_SECTIONS.filter((s) => enabledSections.includes(s.id));
    const secHtml = activeSecs
      .map((s) => {
        const rowsHtml = s.metrics
          .map((code) => {
            const cells = geos
              .map((gk) => {
                const b = bundles[gk];
                const obs = b ? pickObs(b.profile, code) : undefined;
                if (!obs) return "<td>Unavailable</td>";
                const grade = reliabilityOf(obs.quality_flags, obs.value, obs.moe);
                if (!includeUnreliable && grade === "unreliable") {
                  return "<td><strong>Withheld</strong><br><small>Unreliable (CV &gt; 30%)</small></td>";
                }
                const val = formatObservationValue(obs.value, obs.unit, obs.quality_flags, code);
                const sub = obs.value === null ? missingReasonText(obs.missing_reason) : `${obs.period_label} · ${productName(obs.product)}${grade === "unreliable" ? " · CV > 30% unreliable" : ""}`;
                return `<td><strong>${escapeHtml(val)}</strong><br><small>${escapeHtml(sub)}</small></td>`;
              })
              .join("");
            return `<tr><td>${escapeHtml(metrics.name(code))}</td>${cells}</tr>`;
          })
          .join("");
        const headers = geos.map((gk) => `<th>${escapeHtml(bundles[gk]?.name ?? gk)}</th>`).join("");
        return `<h2>${escapeHtml(s.label)}</h2><table><thead><tr><th>Indicator</th>${headers}</tr></thead><tbody>${rowsHtml}</tbody></table>`;
      })
      .join("");

    const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>RE Research Report (${escapeHtml(snapId)})</title>
<style>body{font-family:system-ui,sans-serif;color:#111;max-width:960px;margin:2rem auto;padding:0 1rem;font-size:13px}
h1{font-size:20px;margin-bottom:4px}h2{font-size:15px;margin-top:22px;border-bottom:1px solid #ddd;padding-bottom:4px}
table{width:100%;border-collapse:collapse;margin-top:8px}th,td{border:1px solid #d1d5db;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f3f4f6}.meta{color:#4b5563;font-size:12px;margin-bottom:16px}small{color:#6b7280}</style></head><body>
<h1>RE Buyers & Sellers Institutional Research Report</h1>
<p class="meta">Snapshot: <code>${escapeHtml(snapId)}</code> · As-of: <code>${escapeHtml(sel.asOf ?? "latest")}</code> · Generated: ${escapeHtml(new Date().toISOString())}</p>
<p class="meta">Statistical notice: Null values carry missing reasons and are never zero. Sub-12m forecasts are experimental and unapproved. Attribution: ${escapeHtml(allAttr.join(" "))}</p>
${secHtml}</body></html>`;
    downloadText(`re-research-report-${snapId}.html`, html, "text/html;charset=utf-8;");
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2 no-print">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Configurable Research Report Builder</h1>
          <p className="text-xs text-ink-2">
            Assemble print/PDF-ready institutional briefs across 1–5 markets with snapshot provenance, MOEs, caveats, and source citations.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button type="button" className="btn-terminal" onClick={exportAllCsv} disabled={loading || geos.length === 0}>
            Export CSV
          </button>
          <button type="button" className="btn-terminal" onClick={exportStandaloneHtml} disabled={loading || geos.length === 0}>
            Download HTML
          </button>
          <button
            type="button"
            className="btn-terminal border-accent bg-accent-soft font-semibold"
            onClick={() => window.print()}
            disabled={loading || geos.length === 0}
          >
            Print / Save PDF
          </button>
        </div>
      </div>

      {/* Report Configuration Controls */}
      <section className="panel p-4 space-y-3 no-print" aria-label="Report configuration">
        <div className="flex flex-wrap items-end gap-3">
          {geos.length < MAX && (
            <GeoSearch
              snapshot={sel.snapshot}
              label={`Add market to report (${geos.length}/${MAX})`}
              onSelect={(h) => setGeos([...geos, `${h.geo_type}:${h.geo_id}`].filter((x, i, a) => a.indexOf(x) === i))}
            />
          )}
          {ws.state.watchlist.some((w) => !!parseGeo(w.geo)) && (
            <button
              type="button"
              className="btn-terminal"
              onClick={() =>
                setGeos(
                  ws.state.watchlist
                    .filter((w) => !!parseGeo(w.geo))
                    .slice(0, MAX)
                    .map((w) => w.geo),
                )
              }
            >
              Load Watchlist ({Math.min(MAX, ws.state.watchlist.filter((w) => !!parseGeo(w.geo)).length)})
            </button>
          )}
          <label className="flex items-center gap-1.5 text-xs text-ink-2 pb-1">
            <input type="checkbox" checked={includeUnreliable} onChange={(e) => setIncludeUnreliable(e.target.checked)} />
            Include CV &gt; 30% unreliable estimates
          </label>
        </div>

        <ul className="flex flex-wrap gap-2 text-xs">
          {geos.map((g) => (
            <li key={g} className="inline-flex items-center gap-1.5 rounded border border-axis bg-surface-2 px-2.5 py-1">
              <span>{bundles[g]?.name ?? g}</span>
              <span className="font-mono text-[10px] text-ink-2">{GEO_TYPE_LABEL[parseGeo(g)!.type]}</span>
              <button type="button" className="text-ink-2 hover:text-critical" onClick={() => setGeos(geos.filter((x) => x !== g))}>
                ✕
              </button>
            </li>
          ))}
        </ul>

        <div className="border-t border-line pt-2.5">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-2 mb-1.5">Included Report Sections</p>
          <div className="flex flex-wrap gap-x-4 gap-y-1.5 text-xs">
            {[
              ...REPORT_SECTIONS.map((s) => [s.id, s.label] as const),
              ["trends", "Historical HPI Trends"],
              ["forecasts", "Available Forecasts (<12m)"],
              ["expansion", "Corporate Expansion Events"],
              ["freshness", "Data Freshness & Policy"],
              ["notes", "Local Analyst Notes"],
            ].map(([id, lbl]) => (
              <label key={id} className="flex items-center gap-1.5">
                <input type="checkbox" checked={enabledSections.includes(id)} onChange={() => toggleSection(id)} />
                {lbl}
              </label>
            ))}
          </div>
        </div>
      </section>

      {geos.length === 0 && <Notice kind="info" title="No markets selected">Add 1 to 5 markets above to generate a report.</Notice>}

      {/* Report Body (Print-Formatted) */}
      {geos.length > 0 && (
        <article className="space-y-4" aria-label="Generated research report">
          <header className="panel p-4 space-y-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-lg font-semibold">Institutional Market Brief: {geos.map((g) => bundles[g]?.name ?? g).join(" vs. ")}</h2>
              <span className="font-mono text-xs text-ink-2">Snapshot {snapId}</span>
            </div>
            <p className="text-xs text-ink-2">
              Point-in-time as-of cutoff: <code>{sel.asOf ?? "latest available in snapshot"}</code> · Computed solely from observed public releases. Null values carry explicit missing reasons and are never plotted as zero.
            </p>
          </header>

          {withheldUnreliableCount > 0 && (
            <Notice kind="warning" title={includeUnreliable ? "Report includes statistically unreliable estimates (CV > 30%)" : "Unreliable estimates withheld from report (CV > 30%)"}>
              {includeUnreliable
                ? `${withheldUnreliableCount} indicator value(s) in this report exceed 30% Coefficient of Variation and are flagged.`
                : `${withheldUnreliableCount} indicator value(s) with CV > 30% are withheld ("Withheld (CV > 30%)") across table views and CSV/HTML exports so small-sample noise does not distort briefs.`}
            </Notice>
          )}

          {REPORT_SECTIONS.filter((s) => enabledSections.includes(s.id)).map((sec) => (
            <section key={sec.id} className="panel overflow-hidden">
              <div className="panel-header">
                <h3 className="panel-title">{sec.label}</h3>
              </div>
              <div className="overflow-x-auto">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Indicator</th>
                      {geos.map((gk) => (
                        <th key={gk} scope="col" className="num">
                          {bundles[gk]?.name ?? gk}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {sec.metrics.map((code) => (
                      <tr key={code}>
                        <th scope="row" className="!font-normal">
                          <span className="font-medium">{metrics.name(code)}</span>
                          {metrics.byCode[code]?.caveat && (
                            <span className="block text-[10px] text-ink-2">{metrics.byCode[code].caveat}</span>
                          )}
                        </th>
                        {geos.map((gk) => {
                          const obs = bundles[gk] ? pickObs(bundles[gk].profile, code) : undefined;
                          if (!obs) {
                            return (
                              <td key={gk} className="num text-na">
                                Unavailable
                              </td>
                            );
                          }
                          const grade = reliabilityOf(obs.quality_flags, obs.value, obs.moe);
                          if (!includeUnreliable && grade === "unreliable") {
                            return (
                              <td key={gk} className="num text-critical">
                                <span className="font-semibold">Withheld</span>
                                <span className="block text-[10px] text-critical">Unreliable (CV &gt; 30%)</span>
                              </td>
                            );
                          }
                          return (
                            <td key={gk} className="num">
                              <span className="font-semibold tabular">{formatObservationValue(obs.value, obs.unit, obs.quality_flags, code)}</span>
                              {obs.moe !== null && (
                                <span className="block text-[10px] text-ink-2 tabular">{formatMoe(obs.moe, obs.unit)}</span>
                              )}
                              <span className="block text-[10px] text-ink-2">
                                {obs.value === null ? missingReasonText(obs.missing_reason) : `${obs.period_label} · ${productName(obs.product)}`}
                              </span>
                              {grade && grade !== "reliable" && (
                                <div className="mt-0.5 flex justify-end">
                                  <ReliabilityBadge grade={grade} />
                                </div>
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
          ))}

          {enabledSections.includes("trends") && (
            <section className="panel p-4 space-y-2">
              <h3 className="panel-title">Historical FHFA Purchase-Only HPI Summary</h3>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 text-xs">
                {geos.map((gk) => {
                  const b = bundles[gk];
                  const seg = b?.fhfaSeries?.segments.at(-1);
                  const first = seg?.points.at(0);
                  const last = seg?.points.at(-1);
                  const latest4qAgo = seg && seg.points.length >= 5 ? seg.points[seg.points.length - 5] : null;
                  const yoy = last?.value != null && latest4qAgo?.value ? (last.value - latest4qAgo.value) / latest4qAgo.value : null;
                  return (
                    <div key={gk} className="rounded border border-line bg-surface-2 p-2.5">
                      <p className="font-semibold">{b?.name ?? gk}</p>
                      {seg && last ? (
                        <p className="mt-1 text-ink-2 tabular">
                          Latest ({last.period_label}): <strong className="text-ink">{formatValue(last.value, seg.unit)}</strong>
                          {yoy !== null && <> · 4Q change: <strong className="text-ink">{formatGrowth(yoy)}</strong></>}
                          <span className="block text-[10px] mt-0.5">
                            History {first?.period_label}–{last.period_label} ({seg.points.length} pts) · release {last.release_id}
                          </span>
                        </p>
                      ) : (
                        <p className="mt-1 text-na">
                          {sel.asOf ? `Withheld under strict as-of cutoff (${sel.asOf}): FHFA lacks verified publication dates.` : "Unavailable for this geography."}
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {enabledSections.includes("forecasts") && (
            <section className="panel overflow-hidden">
              <div className="panel-header">
                <h3 className="panel-title">Experimental Short-Horizon Forecasts (&lt;12m)</h3>
                <span className="text-[11px] font-semibold text-warn">Experimental · Unapproved</span>
              </div>
              <div className="overflow-x-auto">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Market</th>
                      <th scope="col">Target</th>
                      <th scope="col" className="num">Horizon</th>
                      <th scope="col" className="num">Point</th>
                      <th scope="col" className="num">80% Interval</th>
                      <th scope="col">Model / Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {geos.flatMap((gk) => {
                      const b = bundles[gk];
                      const sub12 = (b?.forecasts ?? []).filter((f) => f.role === "published" && (f.horizon_unit === "month" || f.horizon_unit === "quarter"));
                      if (!sub12.length) {
                        return [
                          <tr key={`${gk}-none`}>
                            <td>{b?.name ?? gk}</td>
                            <td colSpan={5} className="text-na">
                              {sel.asOf ? `Withheld for as_of=${sel.asOf}` : "No sub-12m forecasts published for this geography."}
                            </td>
                          </tr>,
                        ];
                      }
                      return sub12.map((f) => (
                        <tr key={`${gk}-${f.target}-${f.horizon}`}>
                          <td>{b?.name ?? gk}</td>
                          <td>{f.target.replaceAll("_", " ")}</td>
                          <td className="num">{f.horizon} {f.horizon_unit}</td>
                          <td className="num font-semibold">{formatGrowth(f.point)}</td>
                          <td className="num">{formatGrowth(f.lower)} to {formatGrowth(f.upper)}</td>
                          <td className="text-xs"><code>{f.model}</code> · {f.validation_status.replaceAll("_", " ")}</td>
                        </tr>
                      ));
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {enabledSections.includes("expansion") && (
            <section className="panel p-4 space-y-2 text-xs">
              <h3 className="panel-title">Corporate Expansion Announcements (Research Register)</h3>
              {geos.map((gk) => {
                const b = bundles[gk];
                if (!b) return null;
                if (b.expRestricted) {
                  return (
                    <p key={gk} className="text-ink-2">
                      <strong>{b.name}:</strong> Restricted (<code>403 owner_approval_pending</code>; requires <code>RE_RESEARCH_PREVIEW=1</code>).
                    </p>
                  );
                }
                const evs = b.expEvents ?? [];
                return (
                  <div key={gk}>
                    <p className="font-semibold">{b.name}: {evs.length} matching events</p>
                    {evs.length > 0 && (
                      <ul className="list-disc pl-5 text-ink-2">
                        {evs.slice(0, 5).map((ev) => (
                          <li key={ev.event_id}>
                            {ev.organization} ({ev.announced_on}) · {ev.status} · announced jobs: {ev.jobs_announced?.toLocaleString() ?? "undisclosed"} (unverified)
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                );
              })}
            </section>
          )}

          {enabledSections.includes("freshness") && freshness.data && (
            <section className="panel p-4 space-y-2 text-xs">
              <h3 className="panel-title">Source Freshness Summary ({freshness.data.data.checked_on})</h3>
              <div className="flex flex-wrap gap-3 text-ink-2">
                {Object.entries(freshness.data.data.summary).map(([k, v]) => (
                  <span key={k}>
                    <strong className="text-ink tabular">{v}</strong> {k.replaceAll("_", " ")}
                  </span>
                ))}
              </div>
            </section>
          )}

          {enabledSections.includes("notes") && geos.some((gk) => ws.state.notes[gk]) && (
            <section className="panel p-4 space-y-2 text-xs">
              <h3 className="panel-title">Local Workspace Analyst Notes</h3>
              {geos.map((gk) =>
                ws.state.notes[gk] ? (
                  <div key={gk} className="rounded border border-line bg-surface-2 p-2">
                    <p className="font-semibold">{bundles[gk]?.name ?? gk}</p>
                    <p className="mt-1 whitespace-pre-wrap text-ink-2">{ws.state.notes[gk].text}</p>
                  </div>
                ) : null,
              )}
            </section>
          )}

          <QualityNotice
            snapshotId={snapId}
            attribution={allAttr.length ? allAttr : undefined}
            notes={[
              "Reproducible institutional extract: cite snapshot_id and available_as_of when distributing.",
              "Capped Census medians (such as $3,500+ gross rent or $10,000+ property taxes) reflect open-ended top-coded intervals rather than exact point values.",
              "Restricted & excluded datasets: Realtor.com listing metrics await Owner Decision 18; Redfin Data Center is non-commercial only; nationwide parcel dumps exceed storage/licensing scope.",
              "FHFA HPI backtests are retrospective on revised history; all predictive models remain pending owner approval.",
            ]}
          />
          {geos.length === 1 && parseGeo(geos[0]) && (
            <p className="text-xs text-ink-2 no-print">
              Need the backend-rendered single-market dossier?{" "}
              <a
                href={apiUrl(`/reports/market/${parseGeo(geos[0])!.type}/${parseGeo(geos[0])!.id}`, sel.apiParams)}
                target="_blank"
                rel="noopener"
                className="text-accent underline"
              >
                Open server HTML report →
              </a>
            </p>
          )}
        </article>
      )}
    </div>
  );
}
