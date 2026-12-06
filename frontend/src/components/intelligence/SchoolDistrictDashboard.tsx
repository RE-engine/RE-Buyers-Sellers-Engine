"use client";

import { useState } from "react";
import { Async } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeoType } from "@/types/api";
import type {
  PremiumAnalysisResponse,
  SchoolDistrictDetailResponse,
  SchoolDistrictMarketItem,
  SchoolDistrictRankingsResponse,
  SchoolDistrictStatusResponse,
} from "@/types/intelligence";
import { PremiumChart } from "./PremiumChart";

type TabKey = "market" | "rankings" | "detail" | "premium";

export function SchoolDistrictDashboard() {
  const sel = useSelection();
  const [tab, setTab] = useState<TabKey>("rankings");

  const [marketGeo, setMarketGeo] = useState<{ type: "county" | "metro"; id: string; name: string } | null>(null);
  const [stateFilter, setStateFilter] = useState("48");
  const [rankMetric, setRankMetric] = useState("acs_moved_from_different_state_rate");
  const [districtType, setDistrictType] = useState<"school_district_unified" | "school_district_elementary" | "school_district_secondary">("school_district_unified");
  const [excludeInst, setExcludeInst] = useState(false);

  const [selectedDistrict, setSelectedDistrict] = useState<{ type: GeoType; id: string; name: string } | null>(null);
  const [premiumMarketType, setPremiumMarketType] = useState<"metro" | "county" | "state">("state");
  const [premiumIncludeInst, setPremiumIncludeInst] = useState(false);

  const status = useApi<Envelope<SchoolDistrictStatusResponse>>(
    apiUrl("/intelligence/school-districts/status", { snapshot_id: sel.snapshot }),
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

  // The "premium" tab is not offered: the analysis is outside the approved spec (fair-housing steering risk) and its route
  // answers 403 out_of_approved_scope. The view is kept for an explicit owner and legal decision.
  const premium = useApi<Envelope<PremiumAnalysisResponse>>(
    tab === "premium"
      ? apiUrl("/intelligence/school-districts/premium-analysis", {
          snapshot_id: sel.snapshot,
          market_type: premiumMarketType,
          market_id: premiumMarketType === "state" ? stateFilter || null : marketGeo?.id ?? null,
          geo_type: districtType,
          include_institutional: premiumIncludeInst,
        })
      : null,
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-xl font-semibold">School District Intelligence</h1>
        <span className="rounded bg-warn-soft px-2 py-0.5 text-xs font-semibold text-warn">
          Proposed D1–D3 pending · Outcomes deferred
        </span>
      </div>

      <Notice kind="warning" title="Scope & Fair-Housing Guardrails">
        School performance metrics (test scores, ratings, graduation rates) and college admission claims are{" "}
        <strong>deferred pending formal scope approval (D3)</strong>. Attendance-zone boundaries remain blocked (no national public source).
        Districts with &ge;10% armed-forces or group-quarters populations carry a visible institutional flag per proposed policy D2(a).
      </Notice>

      <Async state={status} empty="Status unavailable.">
        {(env) => (
          <section aria-label="Coverage and source status" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            <div className="rounded-lg border border-line bg-surface p-3">
              <span className="text-ink-2">Unified districts (ACS)</span>
              <p className="mt-1 text-xl font-semibold tabular">{(env.data.snapshot_district_counts.school_district_unified ?? 0).toLocaleString()}</p>
            </div>
            <div className="rounded-lg border border-line bg-surface p-3">
              <span className="text-ink-2">Elementary / Secondary</span>
              <p className="mt-1 text-xl font-semibold tabular">
                {(env.data.snapshot_district_counts.school_district_elementary ?? 0).toLocaleString()} /{" "}
                {(env.data.snapshot_district_counts.school_district_secondary ?? 0).toLocaleString()}
              </p>
            </div>
            <div className="rounded-lg border border-line bg-surface p-3">
              <span className="text-ink-2">EDGE / SDRP crosswalks</span>
              <p className="mt-1 text-sm font-semibold">
                Crosswalk: {env.data.ingested_auxiliary_tables.crosswalk ? "Loaded" : "Pending D1"} · Comparability:{" "}
                {env.data.ingested_auxiliary_tables.comparability ? "Loaded" : "Pending D1"}
              </p>
              <p className="mt-0.5 text-ink-2">GRF13–GRF25 (.xlsx/.sas7bdat) &amp; Census TIGER/SDRP</p>
            </div>
            <div className="rounded-lg border border-line bg-surface p-3">
              <span className="text-ink-2">CCD &amp; attendance zones (B3)</span>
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
        <div id="sd-panel-rankings" role="tabpanel" aria-labelledby="sd-tab-rankings">
        <section className="space-y-3" aria-label="District rankings">
          <div className="flex flex-wrap items-end gap-3 text-xs">
            <label className="flex flex-col gap-1">
              State FIPS
              <input
                type="text"
                maxLength={2}
                className="w-20 rounded border border-axis bg-surface px-2 py-1"
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
                placeholder="e.g. 48"
              />
            </label>
            <label className="flex flex-col gap-1">
              District type
              <select className="rounded border border-axis bg-surface px-2 py-1" value={districtType} onChange={(e) => setDistrictType(e.target.value as typeof districtType)}>
                <option value="school_district_unified">Unified</option>
                <option value="school_district_elementary">Elementary</option>
                <option value="school_district_secondary">Secondary</option>
              </select>
            </label>
            <label className="flex flex-col gap-1">
              Metric
              <select className="rounded border border-axis bg-surface px-2 py-1" value={rankMetric} onChange={(e) => setRankMetric(e.target.value)}>
                <option value="acs_moved_from_different_state_rate">Moved from different state (%)</option>
                <option value="acs_moved_past_year_rate">Moved in past year (%)</option>
                <option value="acs_moved_from_abroad_rate">Moved from abroad (%)</option>
                <option value="acs_households_with_children_share">Households with children (%)</option>
                <option value="acs_median_home_value">Median home value ($)</option>
              </select>
            </label>
            <label className="flex items-center gap-1 pb-1">
              <input type="checkbox" checked={excludeInst} onChange={(e) => setExcludeInst(e.target.checked)} />
              Exclude &ge;10% military/group-quarters districts
            </label>
          </div>

          <Async state={rankings} empty="No ranking rows found for the selected snapshot and filters.">
            {(env) => (
              <div className="space-y-2">
                <p className="text-xs text-ink-2">
                  Release <code>{env.data.release_id}</code> · Flagged institutional districts in view: {env.data.flagged_institutional_count}
                </p>
                <div className="overflow-x-auto rounded-lg border border-line bg-surface">
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col" className="num">Rank</th>
                        <th scope="col">District</th>
                        <th scope="col" className="num">Value</th>
                        <th scope="col" className="num">MOE (90%)</th>
                        <th scope="col">Reliability</th>
                        <th scope="col">Institutional flag (&ge;10%)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {env.data.rows.map((r) => (
                        <tr key={r.geo_id}>
                          <td className="num">{r.rank}</td>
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
                            <div className="text-xs text-ink-2">{r.geo_id} · {r.geo_vintage}</div>
                          </td>
                          <td className="num">{r.value.toLocaleString()}</td>
                          <td className="num">{r.moe !== null ? `±${r.moe.toLocaleString()}` : "—"}</td>
                          <td>{r.reliability ?? "—"}</td>
                          <td>
                            {r.institutional_flag.flagged ? (
                              <span className="rounded bg-warn-soft px-1.5 py-0.5 text-xs font-semibold text-warn">
                                Institutional ({r.institutional_flag.reasons.join(", ")})
                              </span>
                            ) : (
                              <span className="text-xs text-ink-2">{r.institutional_flag.flagged === null ? "Not assessed" : "None"}</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            )}
          </Async>
        </section>
        </div>
      )}

      {tab === "market" && (
        <div id="sd-panel-market" role="tabpanel" aria-labelledby="sd-tab-market">
        <section className="space-y-3" aria-label="Districts in market">
          <GeoSearch
            snapshot={sel.snapshot}
            label="Select county or metro market"
            geoTypes={["county", "metro"]}
            onSelect={(h) => setMarketGeo({ type: h.geo_type as "county" | "metro", id: h.geo_id, name: h.name ?? h.geo_id })}
          />
          {marketGeo && (
            <Async state={inMarket} empty="No district-to-market crosswalk is loaded. It is built from the NCES EDGE relationship files, which await owner decision P2 D1.">
              {(env) => (
                <div className="overflow-x-auto rounded-lg border border-line bg-surface">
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
                          <td className="font-medium">{d.district_name}</td>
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
          <GeoSearch
            snapshot={sel.snapshot}
            label="Select school district"
            geoTypes={["school_district_unified", "school_district_elementary", "school_district_secondary"]}
            onSelect={(h) => setSelectedDistrict({ type: h.geo_type, id: h.geo_id, name: h.name ?? h.geo_id })}
          />
          {selectedDistrict && (
            <Async state={detail} empty="No detail available for this district.">
              {(env) => {
                const d = env.data;
                return (
                  <div className="space-y-3 rounded-lg border border-line bg-surface p-4 text-xs">
                    <h2 className="text-base font-semibold">{d.name ?? d.geo_id}</h2>
                    <p className="text-ink-2">
                      Armed forces 16+ share: {d.institutional_flag.armed_forces_share_pct ?? "—"}% · Group quarters share:{" "}
                      {d.institutional_flag.group_quarters_share_pct ?? "—"}% ·{" "}
                      <strong>
                        {d.institutional_flag.flagged
                          ? "Flagged (>=10% proposed)"
                          : d.institutional_flag.flagged === null
                            ? "Not assessed: the group-quarters input is not ingested until owner decision D2"
                            : "Below institutional threshold"}
                      </strong>
                    </p>
                    <p className="text-ink-2">{d.enrollment_vs_migration.universe_warning}</p>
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

      {tab === "premium" && (
        <section className="space-y-3" aria-label="Within-market housing value differential analysis">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <label className="flex items-center gap-1">
              Market grouping
              <select className="rounded border border-axis bg-surface px-2 py-1" value={premiumMarketType} onChange={(e) => setPremiumMarketType(e.target.value as "metro" | "county" | "state")}>
                <option value="state">Within-state (available now)</option>
                <option value="metro">Within-metro (requires EDGE crosswalk)</option>
                <option value="county">Within-county (requires EDGE crosswalk)</option>
              </select>
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={premiumIncludeInst} onChange={(e) => setPremiumIncludeInst(e.target.checked)} />
              Include &ge;10% institutional districts
            </label>
          </div>
          <Async state={premium} empty="Run against a snapshot with school district ACS estimates.">
            {(env) => {
              const p = env.data;
              return (
                <div className="space-y-3 rounded-lg border border-line bg-surface p-4">
                  <div className="grid gap-2 sm:grid-cols-4 text-xs">
                    <div className="rounded border border-line p-2">
                      <span className="text-ink-2">Comparable districts</span>
                      <p className="text-sm font-semibold tabular">{p.usable_districts} ({p.markets_count} markets)</p>
                    </div>
                    <div className="rounded border border-line p-2">
                      <span className="text-ink-2">WLS within-R²</span>
                      <p className="text-sm font-semibold tabular">{p.wls_within_r2 ?? "—"}</p>
                    </div>
                    <div className="rounded border border-line p-2">
                      <span className="text-ink-2">OLS within-R²</span>
                      <p className="text-sm font-semibold tabular">{p.ols_within_r2 ?? "—"}</p>
                    </div>
                    <div className="rounded border border-line p-2">
                      <span className="text-ink-2">WLS vs OLS stability</span>
                      <p className="text-sm font-semibold tabular">max Δβ = {p.wls_vs_ols_max_coef_diff ?? "—"}</p>
                    </div>
                  </div>
                  {p.districts && p.districts.length > 0 && (
                    <PremiumChart districts={p.districts} title="Residual home-value differentials after observable ACS controls" />
                  )}
                  {p.limitations && (
                    <ul className="list-disc pl-5 text-xs text-ink-2 space-y-0.5">
                      {p.limitations.map((l) => (
                        <li key={l}>{l}</li>
                      ))}
                    </ul>
                  )}
                  <QualityNotice notes={env.notes} attribution={env.attribution} snapshotId={env.snapshot_id} />
                </div>
              );
            }}
          </Async>
        </section>
      )}
    </div>
  );
}
