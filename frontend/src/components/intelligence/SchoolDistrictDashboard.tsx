"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Async } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatMoe, formatValue } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import type { Boundaries } from "@/maps/MarketMap";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeoType, Observation, Profile } from "@/types/api";
import type {
  SchoolDistrictDetailResponse,
  SchoolDistrictMarketItem,
  SchoolDistrictRankingsResponse,
  SchoolDistrictStatusResponse,
} from "@/types/intelligence";

type TabKey = "market" | "rankings" | "detail";

export function SchoolDistrictDashboard() {
  const sel = useSelection();
  const [tab, setTab] = useState<TabKey>("rankings");

  const [marketGeo, setMarketGeo] = useState<{ type: "county" | "metro"; id: string; name: string } | null>(null);
  const [stateFilter, setStateFilter] = useState("48");
  const [rankMetric, setRankMetric] = useState("acs_moved_from_different_state_rate");
  const [districtType, setDistrictType] = useState<"school_district_unified" | "school_district_elementary" | "school_district_secondary">("school_district_unified");
  const [excludeInst, setExcludeInst] = useState(false);
  const [rankQuery, setRankQuery] = useState("");
  const [compareIds, setCompareIds] = useState<string[]>([]);

  const [selectedDistrict, setSelectedDistrict] = useState<{ type: GeoType; id: string; name: string } | null>(null);

  const status = useApi<Envelope<SchoolDistrictStatusResponse>>(
    apiUrl("/intelligence/school-districts/status", { snapshot_id: sel.snapshot }),
  );
  const stateBounds = useApi<Boundaries>(apiUrl("/boundaries/state", { snapshot_id: sel.snapshot }));
  const stateOptions = useMemo(
    () =>
      [...(stateBounds.data?.features ?? [])]
        .map((f) => ({ id: f.properties.geo_id, name: f.properties.name }))
        .sort((a, b) => a.name.localeCompare(b.name)),
    [stateBounds.data],
  );

  const inMarket = useApi<Envelope<{ market_type: string; market_id: string; districts: SchoolDistrictMarketItem[] }>>(
    tab === "market" && marketGeo
      ? apiUrl("/intelligence/school-districts/in-market", {
          snapshot_id: sel.snapshot,
          geo_type: marketGeo.type,
          geo_id: marketGeo.id,
        })
      : null,
  );

  const rankings = useApi<Envelope<SchoolDistrictRankingsResponse>>(
    tab === "rankings"
      ? apiUrl("/intelligence/school-districts/rankings", {
          snapshot_id: sel.snapshot,
          metric: rankMetric,
          geo_type: districtType,
          state: stateFilter || null,
          exclude_institutional: excludeInst,
          as_of: sel.asOf,
        })
      : null,
  );

  const detail = useApi<Envelope<SchoolDistrictDetailResponse>>(
    tab === "detail" && selectedDistrict
      ? apiUrl(`/intelligence/school-districts/${selectedDistrict.type}/${selectedDistrict.id}/detail`, {
          snapshot_id: sel.snapshot,
          as_of: sel.asOf,
        })
      : null,
  );

  const districtProfile = useApi<Envelope<Profile>>(
    tab === "detail" && selectedDistrict
      ? apiUrl(`/geographies/${selectedDistrict.type}/${selectedDistrict.id}/profile`, sel.apiParams)
      : null,
  );

  const toggleCompare = (geoKeyStr: string) => {
    setCompareIds((prev) =>
      prev.includes(geoKeyStr) ? prev.filter((x) => x !== geoKeyStr) : prev.length < 5 ? [...prev, geoKeyStr] : prev,
    );
  };

  const profileObs = (code: string): Observation | undefined => {
    if (!districtProfile.data) return undefined;
    const all = Object.values(districtProfile.data.data).flat();
    return all.find((o) => o.metric_code === code && o.category === "");
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">School District Intelligence</h1>
          <p className="text-xs text-ink-2">District-level household migration, ACS demographic descriptors, institutional flags, and boundary comparability.</p>
        </div>
        <span className="rounded border border-warn/50 bg-warn-soft px-2 py-0.5 text-xs font-semibold text-warn">
          Proposed D1–D3 pending · Outcomes deferred
        </span>
      </div>

      <Notice kind="warning" title="Scope & Fair-Housing Guardrails">
        School performance metrics (test scores, ratings, graduation rates) and college admission claims are{" "}
        <strong>deferred pending formal scope approval (D3)</strong>. Within-market housing price differential modeling (<code>/premium-analysis</code>)
        is disabled (<code>HTTP 403 out_of_approved_scope</code>). Attendance-zone boundaries remain blocked (no national public source). Districts with{" "}
        &ge;10% armed-forces or group-quarters populations carry a visible institutional flag per proposed policy D2(a).
      </Notice>

      <Async state={status} empty="Status unavailable.">
        {(env) => (
          <section aria-label="Coverage and source status" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div className="kpi-tile">
              <span className="kpi-label">Unified districts (ACS)</span>
              <p className="kpi-value">{(env.data.snapshot_district_counts.school_district_unified ?? 0).toLocaleString()}</p>
            </div>
            <div className="kpi-tile">
              <span className="kpi-label">Elementary / Secondary</span>
              <p className="kpi-value">
                {(env.data.snapshot_district_counts.school_district_elementary ?? 0).toLocaleString()} /{" "}
                {(env.data.snapshot_district_counts.school_district_secondary ?? 0).toLocaleString()}
              </p>
            </div>
            <div className="kpi-tile">
              <span className="kpi-label">EDGE / SDRP crosswalks</span>
              <p className="mt-1 text-sm font-semibold">
                Crosswalk: {env.data.ingested_auxiliary_tables.crosswalk ? "Loaded" : "Pending D1"} · Comparability:{" "}
                {env.data.ingested_auxiliary_tables.comparability ? "Loaded" : "Pending D1"}
              </p>
              <p className="mt-0.5 text-ink-2">GRF13–GRF25 (.xlsx/.sas7bdat) &amp; Census TIGER/SDRP</p>
            </div>
            <div className="kpi-tile">
              <span className="kpi-label">CCD &amp; attendance zones (B3)</span>
              <p className="mt-1 text-sm font-semibold">
                {env.data.ingested_auxiliary_tables.enrollment ? "CCD Loaded" : "CCD Pending D1"} · Zones: Blocked (B3)
              </p>
              <p className="mt-0.5 text-ink-2">
                {env.data.attendance_zone_gap
                  ? `SABS ${env.data.attendance_zone_gap.sabs_available_school_years.join(", ")} archival only`
                  : "No post-2016 public SABS catchment release"}
              </p>
            </div>
          </section>
        )}
      </Async>

      <div className="flex flex-wrap gap-1 border-b border-line" role="tablist" aria-label="School district sections">
        {(
          [
            ["rankings", "Mobility Rankings & Institutional Flags"],
            ["market", "Districts in Market (Crosswalk)"],
            ["detail", "Enrollment vs Mobility & Boundary Check"],
          ] as [TabKey, string][]
        ).map(([k, label]) => (
          <button
            key={k}
            id={`sd-tab-${k}`}
            role="tab"
            type="button"
            aria-selected={tab === k}
            aria-controls={`sd-panel-${k}`}
            onClick={() => setTab(k)}
            className={`px-3 py-2 text-sm border-b-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent ${
              tab === k ? "border-accent font-semibold text-accent" : "border-transparent text-ink-2 hover:text-ink"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "rankings" && (
        <div id="sd-panel-rankings" role="tabpanel" aria-labelledby="sd-tab-rankings" className="space-y-3">
          <div className="panel flex flex-wrap items-end gap-3 p-3 text-xs">
            {stateOptions.length > 0 && (
              <label className="flex flex-col gap-1">
                <span className="font-semibold uppercase tracking-wider text-ink-2">State</span>
                <select className="control-input" value={stateFilter} onChange={(e) => setStateFilter(e.target.value)}>
                  <option value="">All states</option>
                  {stateOptions.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} ({s.id})
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="flex flex-col gap-1">
              <span className="font-semibold uppercase tracking-wider text-ink-2">State FIPS</span>
              <input
                type="text"
                maxLength={2}
                className="control-input w-20 font-mono"
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
                placeholder="e.g. 48"
              />
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-semibold uppercase tracking-wider text-ink-2">District type</span>
              <select className="control-input" value={districtType} onChange={(e) => setDistrictType(e.target.value as typeof districtType)}>
                <option value="school_district_unified">Unified</option>
                <option value="school_district_elementary">Elementary</option>
                <option value="school_district_secondary">Secondary</option>
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-semibold uppercase tracking-wider text-ink-2">Metric</span>
              <select className="control-input" value={rankMetric} onChange={(e) => setRankMetric(e.target.value)}>
                <option value="acs_moved_from_different_state_rate">Moved from different state (%)</option>
                <option value="acs_moved_past_year_rate">Moved in past year (%)</option>
                <option value="acs_moved_from_abroad_rate">Moved from abroad (%)</option>
                <option value="acs_households_with_children_share">Households with children (%)</option>
                <option value="acs_median_home_value">Median home value ($)</option>
                <option value="acs_median_household_income">Median household income ($)</option>
                <option value="acs_price_to_income">Price-to-income ratio</option>
                <option value="acs_homeownership_rate">Homeownership rate (%)</option>
              </select>
            </label>
            <label className="flex flex-col gap-1">
              <span className="font-semibold uppercase tracking-wider text-ink-2">Filter district</span>
              <input
                type="search"
                className="control-input w-48"
                placeholder="District name or GEOID…"
                value={rankQuery}
                onChange={(e) => setRankQuery(e.target.value)}
              />
            </label>
            <label className="flex items-center gap-1.5 pb-1.5">
              <input type="checkbox" checked={excludeInst} onChange={(e) => setExcludeInst(e.target.checked)} />
              Exclude &ge;10% military/group-quarters districts
            </label>
            {compareIds.length >= 2 && (
              <Link href={sel.href("/compare/", { geos: compareIds.join(","), metric: rankMetric })} className="btn-terminal text-accent">
                Compare Selected ({compareIds.length}) →
              </Link>
            )}
            {rankings.data && (
              <button
                type="button"
                className="btn-terminal"
                onClick={() => {
                  const env = rankings.data!;
                  const csv = buildCsv(
                    ["rank", "geo_id", "name", "value", "moe", "unit", "reliability", "institutional_flag"],
                    env.data.rows.map((r) => [
                      r.rank,
                      r.geo_id,
                      r.name,
                      r.value,
                      r.moe,
                      r.unit,
                      r.reliability,
                      r.institutional_flag.flagged === null ? "Not assessed" : String(r.institutional_flag.flagged),
                    ]),
                    { snapshotId: env.snapshot_id, asOf: env.available_as_of, releaseId: env.data.release_id, attribution: env.attribution },
                  );
                  downloadCsv(`school-districts-${districtType}-${rankMetric}.csv`, csv);
                }}
              >
                Export CSV
              </button>
            )}
          </div>
          <section className="space-y-3" aria-label="District rankings">

            <Async state={rankings} empty="No ranking rows found for the selected snapshot and filters.">
              {(env) => {
                const q = rankQuery.trim().toLowerCase();
                const filteredRows = q
                  ? env.data.rows.filter((r) => (r.name ?? "").toLowerCase().includes(q) || r.geo_id.toLowerCase().includes(q))
                  : env.data.rows;
                return (
                  <div className="space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-2">
                      <span>
                        Release <code>{env.data.release_id}</code> · Flagged institutional districts in view: {env.data.flagged_institutional_count}
                      </span>
                      <span>Check 2–5 districts to compare side-by-side (outcomes, test scores and ratings are deferred).</span>
                    </div>
                    <div className="panel overflow-x-auto">
                      <table className="data">
                        <thead>
                          <tr>
                            <th scope="col">Select</th>
                            <th scope="col" className="num">Rank</th>
                            <th scope="col">District</th>
                            <th scope="col" className="num">Value</th>
                            <th scope="col" className="num">MOE (90%)</th>
                            <th scope="col">Reliability</th>
                            <th scope="col">Institutional flag (&ge;10%)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {filteredRows.map((r) => {
                            const key = `${districtType}:${r.geo_id}`;
                            const checked = compareIds.includes(key);
                            return (
                              <tr key={r.geo_id}>
                                <td>
                                  <input
                                    type="checkbox"
                                    aria-label={`Select ${r.name ?? r.geo_id} for comparison`}
                                    checked={checked}
                                    onChange={() => toggleCompare(key)}
                                  />
                                </td>
                                <td className="num font-mono">{r.rank}</td>
                                <td>
                                  <button
                                    type="button"
                                    className="text-left font-medium text-accent underline"
                                    onClick={() => {
                                      setSelectedDistrict({ type: districtType, id: r.geo_id, name: r.name ?? r.geo_id });
                                      setTab("detail");
                                    }}
                                  >
                                    {r.name ?? r.geo_id}
                                  </button>
                                  <div className="font-mono text-[11px] text-ink-2">{r.geo_id} · {r.geo_vintage}</div>
                                </td>
                                <td className="num font-semibold">{formatValue(r.value, r.unit)}</td>
                                <td className="num">{r.moe !== null ? formatMoe(r.moe, r.unit) : "—"}</td>
                                <td>{r.reliability ?? "—"}</td>
                                <td>
                                  {r.institutional_flag.flagged ? (
                                    <span className="rounded border border-warn/50 bg-warn-soft px-1.5 py-0.5 text-xs font-semibold text-warn">
                                      Institutional ({r.institutional_flag.reasons.join(", ")})
                                    </span>
                                  ) : (
                                    <span className="text-xs text-ink-2">{r.institutional_flag.flagged === null ? "Not assessed" : "None"}</span>
                                  )}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                    <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                  </div>
                );
              }}
            </Async>
          </section>
        </div>
      )}

      {tab === "market" && (
        <div id="sd-panel-market" role="tabpanel" aria-labelledby="sd-tab-market">
          <section className="space-y-3" aria-label="Districts in market">
            <div className="panel p-3">
              <GeoSearch
                snapshot={sel.snapshot}
                label="Select county or metro market"
                geoTypes={["county", "metro"]}
                onSelect={(h) => setMarketGeo({ type: h.geo_type as "county" | "metro", id: h.geo_id, name: h.name ?? h.geo_id })}
              />
            </div>
            {marketGeo && (
              <Async state={inMarket} empty="No district-to-market crosswalk is loaded. It is built from the NCES EDGE relationship files, which await owner decision P2 D1.">
                {(env) => (
                  <div className="panel overflow-x-auto">
                    <table className="data">
                      <thead>
                        <tr>
                          <th scope="col">District</th>
                          <th scope="col">Type</th>
                          <th scope="col" className="num">District in market</th>
                          <th scope="col" className="num">Market area share</th>
                          <th scope="col">Boundary status</th>
                          <th scope="col">Institutional flag</th>
                        </tr>
                      </thead>
                      <tbody>
                        {env.data.districts.map((d) => (
                          <tr key={`${d.geo_id}-${d.geo_vintage}`}>
                            <td className="font-medium">
                              <button
                                type="button"
                                className="text-left text-accent underline"
                                onClick={() => {
                                  setSelectedDistrict({ type: d.geo_type as GeoType, id: d.geo_id, name: d.district_name });
                                  setTab("detail");
                                }}
                              >
                                {d.district_name}
                              </button>
                            </td>
                            <td>{d.geo_type.replace("school_district_", "")}</td>
                            <td className="num">{(d.district_land_share * 100).toFixed(1)}%</td>
                            <td className="num">{(d.market_land_share * 100).toFixed(1)}%</td>
                            <td>{d.boundary_comparable ? "Comparable" : d.boundary_status}</td>
                            <td>{d.institutional_flag.flagged ? "Flagged (>=10%)" : d.institutional_flag.flagged === null ? "Not assessed" : "Clear"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Async>
            )}
          </section>
        </div>
      )}

      {tab === "detail" && (
        <div id="sd-panel-detail" role="tabpanel" aria-labelledby="sd-tab-detail">
          <section className="space-y-3" aria-label="District detail">
            <div className="panel p-3">
              <GeoSearch
                snapshot={sel.snapshot}
                label="Select school district"
                geoTypes={["school_district_unified", "school_district_elementary", "school_district_secondary"]}
                onSelect={(h) => setSelectedDistrict({ type: h.geo_type, id: h.geo_id, name: h.name ?? h.geo_id })}
              />
            </div>
            {selectedDistrict && (
              <Async state={detail} empty="No detail available for this district.">
                {(env) => {
                  const d = env.data;
                  const mobilityEntries = Object.entries(d.enrollment_vs_migration.acs_household_mobility.metrics ?? {});
                  return (
                    <div className="panel p-4 space-y-4 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                        <div>
                          <span className="font-mono text-[10px] uppercase tracking-wider text-accent">
                            {d.geo_type.replace("school_district_", "")} district · {d.geo_id}
                          </span>
                          <h2 className="text-base font-semibold text-ink">{d.name ?? d.geo_id}</h2>
                        </div>
                        <Link href={sel.href("/explore/", { geo: `${d.geo_type}:${d.geo_id}` })} className="btn-terminal">
                          Open full market profile →
                        </Link>
                      </div>

                      <p className="text-ink-2">
                        Armed forces 16+ share: {d.institutional_flag.armed_forces_share_pct ?? "—"}% · Group quarters share:{" "}
                        {d.institutional_flag.group_quarters_share_pct ?? "—"}% ·{" "}
                        <strong className="text-ink">
                          {d.institutional_flag.flagged
                            ? "Flagged (>=10% proposed)"
                            : d.institutional_flag.flagged === null
                              ? "Not assessed: the group-quarters input is not ingested until owner decision D2"
                              : "Below institutional threshold"}
                        </strong>
                      </p>

                      {districtProfile.data && (
                        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                          {[
                            ["Median home value", "acs_median_home_value"],
                            ["Median household income", "acs_median_household_income"],
                            ["Price-to-income", "acs_price_to_income"],
                            ["Households w/ children", "acs_households_with_children_share"],
                          ].map(([lbl, code]) => {
                            const o = profileObs(code);
                            return (
                              <div key={code} className="rounded border border-line bg-surface-2 p-2.5">
                                <span className="text-ink-2">{lbl}</span>
                                <p className="mt-0.5 text-sm font-semibold tabular text-ink">{o ? formatValue(o.value, o.unit) : "Unavailable"}</p>
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {mobilityEntries.length > 0 && (
                        <div>
                          <h3 className="mb-1.5 font-semibold text-ink">ACS Household Mobility ({d.enrollment_vs_migration.acs_household_mobility.universe})</h3>
                          <table className="data">
                            <thead>
                              <tr>
                                <th scope="col">Mobility Measure</th>
                                <th scope="col">Period</th>
                                <th scope="col" className="num">Value</th>
                                <th scope="col" className="num">MOE (90%)</th>
                              </tr>
                            </thead>
                            <tbody>
                              {mobilityEntries.map(([code, m]) => (
                                <tr key={code}>
                                  <td>{code.replaceAll("_", " ")}</td>
                                  <td>{m.period_label}</td>
                                  <td className="num">{formatValue(m.value, m.unit)}</td>
                                  <td className="num">{formatMoe(m.moe, m.unit) ?? "—"}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}

                      <div className="rounded border border-line bg-surface-2 p-3 space-y-1 text-ink-2">
                        <p className="font-semibold text-ink">Methodological Limitations &amp; Unavailable Features</p>
                        <p>• {d.enrollment_vs_migration.universe_warning}</p>
                        <p>• Housing price premium modeling (<code>/premium-analysis</code>): Unavailable (<code>403 out_of_approved_scope</code>; fair-housing steering guardrail).</p>
                        <p>• Educational indicators (test scores, ratings, selective university admissions): Deferred pending owner decision D3.</p>
                        <p>• Attendance-zone boundaries: Blocked (B3; SABS 2013–2014 / 2015–2016 archival only).</p>
                      </div>

                      {d.boundary_comparability.length > 0 && (
                        <div className="rounded border border-line bg-page p-2">
                          <span className="font-semibold">Boundary comparability checks:</span>{" "}
                          {d.boundary_comparability
                            .map((c) => `${c.from_vintage}→${c.to_vintage}: ${c.comparable ? "comparable" : c.status}`)
                            .join(" · ")}
                        </div>
                      )}

                      {d.enrollment_vs_migration.nces_enrollment.series.length > 0 ? (
                        <table className="data">
                          <thead>
                            <tr>
                              <th scope="col">School year</th>
                              <th scope="col" className="num">Total enrollment</th>
                              <th scope="col" className="num">PK–5</th>
                              <th scope="col" className="num">Grades 6–8</th>
                              <th scope="col" className="num">Grades 9–12</th>
                            </tr>
                          </thead>
                          <tbody>
                            {d.enrollment_vs_migration.nces_enrollment.series.map((s) => (
                              <tr key={s.school_year}>
                                <td>{s.school_year}</td>
                                <td className="num">{s.total_enrollment?.toLocaleString() ?? `Unavailable (${s.missing_reason})`}</td>
                                <td className="num">{s.pk_5_enrollment?.toLocaleString() ?? "—"}</td>
                                <td className="num">{s.grades_6_8_enrollment?.toLocaleString() ?? "—"}</td>
                                <td className="num">{s.grades_9_12_enrollment?.toLocaleString() ?? "—"}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      ) : (
                        <p className="text-ink-2">NCES CCD enrollment series not yet ingested (pending D1).</p>
                      )}
                      <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                    </div>
                  );
                }}
              </Async>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
