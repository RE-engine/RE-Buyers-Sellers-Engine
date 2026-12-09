"use client";

import Link from "next/link";
import { useState } from "react";
import { Async, useMetrics } from "@/components/Async";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatGrowth, formatValue } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, Observation, Profile, Signals } from "@/types/api";
import type {
  EventStudyResponse,
  ExpansionEventItem,
  ExpansionListResponse,
  ExpansionSummaryResponse,
} from "@/types/intelligence";
import { EventStudyChart } from "./EventStudyChart";
import { ExpansionGeoMap } from "./ExpansionGeoMap";

const STATUS_BADGE: Record<string, string> = {
  operational: "bg-good-soft text-good border border-good/40",
  under_construction: "bg-accent-soft text-accent border border-accent/40",
  confirmed: "bg-accent-soft text-accent border border-accent/40",
  delayed: "bg-warn-soft text-warn border border-warn/40",
  cancelled: "bg-critical-soft text-critical border border-critical/40",
  withdrawn: "bg-critical-soft text-critical border border-critical/40",
  reported: "bg-surface-2 text-ink-2 border border-line",
  corroborated: "bg-surface-2 text-ink border border-axis",
};

const VERIFICATION_BADGE: Record<string, { label: string; cls: string }> = {
  primary_verified: { label: "Primary source checked", cls: "text-good" },
  secondary_verified: { label: "Secondary source checked", cls: "text-accent" },
  partially_verified: { label: "Partially checked", cls: "text-warn" },
  unverified: { label: "Unverified", cls: "text-ink-2" },
};

const fmtUsd = (v: number | null) => {
  if (v === null) return "—";
  if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `$${(v / 1e6).toFixed(1)}M`;
  return `$${v.toLocaleString()}`;
};

export function ExpansionDashboard() {
  const sel = useSelection();
  const metrics = useMetrics();
  const [intlOnly, setIntlOnly] = useState(true);
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [verificationFilter, setVerificationFilter] = useState("");
  const [sectorFilter, setSectorFilter] = useState("");
  const [stateFilter, setStateFilter] = useState<string | null>(null);
  const [sortBy, setSortBy] = useState<"announced_desc" | "announced_asc" | "jobs_desc" | "capex_desc" | "org">("announced_desc");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [panelName, setPanelName] = useState("fhfa_metro_quarterly");
  const [matching, setMatching] = useState("multi_pre_covariate");
  const [excludeCancelled, setExcludeCancelled] = useState(true);
  const [excludeSameState, setExcludeSameState] = useState(false);

  const summary = useApi<Envelope<ExpansionSummaryResponse>>(
    apiUrl("/intelligence/expansion/summary", {
      snapshot_id: sel.snapshot,
      international_only: intlOnly,
      as_of: sel.asOf,
    }),
  );

  const events = useApi<Envelope<ExpansionListResponse>>(
    apiUrl("/intelligence/expansion/events", {
      snapshot_id: sel.snapshot,
      international_only: intlOnly,
      status: statusFilter || null,
      event_type: typeFilter || null,
      state: stateFilter,
      q: query.trim() || null,
      as_of: sel.asOf,
      limit: 100,
    }),
  );

  const study = useApi<Envelope<EventStudyResponse>>(
    apiUrl("/intelligence/expansion/event-study", {
      snapshot_id: sel.snapshot,
      panel_name: panelName,
      scope: intlOnly ? "international" : "all",
      matching,
      exclude_cancelled: excludeCancelled,
      exclude_same_state: excludeSameState,
      as_of: sel.asOf,
    }),
  );

  const sectors = [...new Set((events.data?.data.events ?? []).map((e) => e.sector).filter((s): s is string => !!s))].sort();
  const filteredEvents = (events.data?.data.events ?? [])
    .filter((ev) => !verificationFilter || (ev.verification_status ?? "unverified") === verificationFilter)
    .filter((ev) => !sectorFilter || ev.sector === sectorFilter)
    .sort((a, b) => {
      if (sortBy === "announced_asc") return a.announced_on.localeCompare(b.announced_on);
      if (sortBy === "jobs_desc") return (b.jobs_announced ?? -1) - (a.jobs_announced ?? -1);
      if (sortBy === "capex_desc") return (b.investment_usd ?? -1) - (a.investment_usd ?? -1);
      if (sortBy === "org") return a.organization.localeCompare(b.organization);
      return b.announced_on.localeCompare(a.announced_on);
    });

  const selectedEvent: ExpansionEventItem | null =
    filteredEvents.find((e) => e.event_id === selectedId) ?? filteredEvents[0] ?? null;

  const eventSignalTarget = selectedEvent?.metro
    ? { type: "metro" as const, id: selectedEvent.metro }
    : selectedEvent?.county
      ? { type: "county" as const, id: selectedEvent.county }
      : null;

  const localSignals = useApi<Envelope<Signals>>(
    eventSignalTarget ? apiUrl(`/geographies/${eventSignalTarget.type}/${eventSignalTarget.id}/signals`, sel.apiParams) : null,
  );
  const localProfileTarget = selectedEvent?.county
    ? { type: "county" as const, id: selectedEvent.county }
    : selectedEvent?.metro
      ? { type: "metro" as const, id: selectedEvent.metro }
      : null;
  const localProfile = useApi<Envelope<Profile>>(
    localProfileTarget ? apiUrl(`/geographies/${localProfileTarget.type}/${localProfileTarget.id}/profile`, sel.apiParams) : null,
  );
  const localObsList: Observation[] = localProfile.data?.data
    ? Object.values(localProfile.data.data).flat().filter((o): o is Observation => !!o && typeof o === "object" && "metric_code" in o)
    : [];
  const pickLocal = (code: string, category = "") => localObsList.find((o) => o.metric_code === code && o.category === category);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Corporate Expansion Intelligence</h1>
          <p className="text-xs text-ink-2">Verified announcement lifecycle, spatial distribution, and matched-market event studies.</p>
        </div>
        <span className="rounded border border-warn/50 bg-warn-soft px-2 py-0.5 text-xs font-semibold text-warn">
          Research-only · Owner gates D1–D5 open
        </span>
      </div>

      <Notice kind="experimental" title="Research-only and association-only">
        Event ingestion and UI exposure await owner decisions D1–D5. Announced jobs and capital investment are{" "}
        <strong>company-announced, unverified</strong> estimates. Event-study comparisons measure descriptive associations relative to matched
        markets, never causal impacts.
      </Notice>

      <Async state={summary} empty="No summary available.">
        {(env) => {
          const s = env.data.summary;
          return (
            <section aria-label="Register summary" className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div className="kpi-tile">
                <p className="kpi-label">Recorded events ({env.data.scope})</p>
                <p className="kpi-value">{s.total_events}</p>
                <p className="mt-1 text-xs text-ink-2">
                  {s.international_events} international · {s.domestic_events} domestic
                  {s.closure_events ? ` · ${s.closure_events} closure` : ""}
                  {env.data.evidence_specific_events !== undefined && ` · ${env.data.evidence_specific_events} primary release`}
                  {env.data.evidence_accessible_events !== undefined && ` (${env.data.evidence_accessible_events} HTTP 200)`}
                </p>
                <p className="mt-1 text-xs text-warn">
                  Analyst-confirmed: {s.analyst_confirmed_events ?? 0} of {s.total_events}. Source tiers are automated checks, not analyst verification.
                </p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Geographic coverage</p>
                <p className="kpi-value">{s.unique_metros} metros</p>
                <p className="mt-1 text-xs text-ink-2">
                  {s.unique_counties} counties · {Object.keys(s.by_headquarters_country).length} HQ countries
                </p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Lifecycle adjustments</p>
                <p className="kpi-value">{s.delayed_or_cancelled_history_count}</p>
                <p className="mt-1 text-xs text-ink-2">
                  Delayed/canceled history · {s.revised_events} revised scope
                </p>
              </div>
              <div className="kpi-tile">
                <p className="kpi-label">Median lag to operational</p>
                <p className="kpi-value">
                  {s.median_days_to_operational !== null ? `${Math.round(s.median_days_to_operational)} d` : "—"}
                </p>
                <p className="mt-1 text-xs text-ink-2">
                  {s.observations_with_operational_date} events with observed operational date
                </p>
              </div>
            </section>
          );
        }}
      </Async>

      {events.data && (
        <ExpansionGeoMap
          events={events.data.data.events}
          selectedState={stateFilter}
          onSelectState={setStateFilter}
          snapshot={sel.snapshot}
        />
      )}

      <section className="panel p-4 space-y-3" aria-label="Event study">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold">Historical Event Study (Matched Comparison Markets)</h2>
            <p className="text-xs text-ink-2">
              Point-in-time anchored strictly after public announcement; controls matched on pre-announcement history only.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 text-xs">
            <label className="flex items-center gap-1">
              Panel
              <select className="control-input py-1" value={panelName} onChange={(e) => setPanelName(e.target.value)}>
                <option value="fhfa_metro_quarterly">FHFA Metro HPI (Quarterly)</option>
                <option value="fhfa_county_annual">FHFA County HPI (Annual)</option>
                <option value="pep_metro_v2019">PEP Metro Population (v2019)</option>
                <option value="pep_metro_v2025">PEP Metro Population (v2025)</option>
              </select>
            </label>
            <label className="flex items-center gap-1">
              Matching
              <select className="control-input py-1" value={matching} onChange={(e) => setMatching(e.target.value)}>
                <option value="multi_pre_covariate">Multi-period pre-trend</option>
                <option value="pre_trend">Cumulative pre-trend</option>
              </select>
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={excludeCancelled} onChange={(e) => setExcludeCancelled(e.target.checked)} />
              Exclude canceled
            </label>
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={excludeSameState} onChange={(e) => setExcludeSameState(e.target.checked)} />
              Out-of-state controls only
            </label>
          </div>
        </div>

        <Async state={study} empty="Load a built snapshot to compute empirical event-study panels against real FHFA/PEP data.">
          {(env) => {
            const d = env.data;
            return (
              <div className="space-y-3">
                <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-5 text-xs">
                  <div className="rounded border border-line bg-surface-2 p-2">
                    <span className="text-ink-2">Evaluated events</span>
                    <p className="text-sm font-semibold tabular">{d.n_events} ({d.excluded.length} excluded)</p>
                  </div>
                  <div className="rounded border border-line bg-surface-2 p-2">
                    <span className="text-ink-2">Mean abnormal diff</span>
                    <p className="text-sm font-semibold tabular">
                      {d.mean_abnormal_pct !== null ? `${d.mean_abnormal_pct > 0 ? "+" : ""}${d.mean_abnormal_pct.toFixed(2)}%` : "—"}
                    </p>
                  </div>
                  <div className="rounded border border-line bg-surface-2 p-2">
                    <span className="text-ink-2">Randomization p-value</span>
                    <p className="text-sm font-semibold tabular">{d.p_value !== null ? d.p_value.toFixed(4) : "—"}</p>
                    {d.calendar_clustered_p_value !== undefined && d.calendar_clustered_p_value !== null && (
                      <span className="text-[11px] text-ink-2 tabular">
                        Cluster p={d.calendar_clustered_p_value.toFixed(4)}
                      </span>
                    )}
                  </div>
                  <div className="rounded border border-line bg-surface-2 p-2">
                    <span className="text-ink-2">Pre-trend p-value</span>
                    <p className="text-sm font-semibold tabular">{d.pre_trend_p_value !== null ? d.pre_trend_p_value.toFixed(4) : "—"}</p>
                  </div>
                  <div className="rounded border border-line bg-surface-2 p-2">
                    <span className="text-ink-2">MDE (80% power)</span>
                    <p className="text-sm font-semibold tabular">{d.mde_80_pct !== null ? `±${d.mde_80_pct.toFixed(2)}%` : "—"}</p>
                  </div>
                </div>

                {d.dynamic_profile.length > 0 && (
                  <EventStudyChart
                    points={d.dynamic_profile}
                    periodUnit={d.period_unit}
                    title={`Event-time path (${d.metric_code}, ${d.pre} pre / ${d.post} post ${d.period_unit})`}
                  />
                )}

                <div className="grid gap-3 md:grid-cols-2 text-xs">
                  <div className="rounded border border-line bg-surface-2 p-2.5">
                    <p className="font-semibold">Out-of-sample predictive usefulness</p>
                    <p className="mt-1 text-ink-2">
                      Verdict: <strong className="text-ink">{d.predictive_usefulness.verdict.replaceAll("_", " ")}</strong> ·{" "}
                      Evaluated folds: {d.predictive_usefulness.evaluated_events}
                      {d.predictive_usefulness.mae_improvement_pct !== null && (
                        <> · MAE delta: {d.predictive_usefulness.mae_improvement_pct}%</>
                      )}
                    </p>
                  </div>
                  <div className="rounded border border-line bg-surface-2 p-2.5">
                    <p className="font-semibold">Robustness &amp; Sensitivity</p>
                    <p className="mt-1 text-ink-2">
                      Leave-one-out range:{" "}
                      {d.leave_one_out_range
                        ? `${(d.leave_one_out_range[0] * 100).toFixed(2)}% to ${(d.leave_one_out_range[1] * 100).toFixed(2)}%`
                        : "—"}
                      {d.sensitivity_including_cancelled && (
                        <> · Incl. canceled (ITT): {d.sensitivity_including_cancelled.mean_abnormal_pct ?? "—"}% (n={d.sensitivity_including_cancelled.n_events})</>
                      )}
                      {typeof d.contaminated_controls_filtered === "number" && d.contaminated_controls_filtered > 0 && (
                        <> · Blocked control pairs: {d.contaminated_controls_filtered.toLocaleString()}</>
                      )}
                      {typeof d.geo_not_in_panel_count === "number" && d.geo_not_in_panel_count > 0 && (
                        <> · Unmatched panel geos (MD-split CBSAs): {d.geo_not_in_panel_count}</>
                      )}
                    </p>
                  </div>
                </div>
                <QualityNotice notes={[...d.warnings, ...env.notes]} attribution={env.attribution} snapshotId={env.snapshot_id} />
              </div>
            );
          }}
        </Async>
      </section>

      <section className="space-y-3" aria-label="Curated event register">
        <div className="panel p-3 space-y-2">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold">Draft announcement register (unreviewed)</h2>
              <p className="text-xs text-ink-2">
                Distinguishes announcement date from construction, opening, operational, delay and cancellation milestones. Compiled
                without analyst review: where the evidence is only a publisher&apos;s news index, the event is unchecked (owner decision D1).
              </p>
            </div>
            {events.data && (
              <button
                type="button"
                className="btn-terminal"
                onClick={() => {
                  const csv = buildCsv(
                    ["event_id", "organization", "hq_country", "event_type", "state", "metro", "announced_on", "status", "verification_status", "jobs_announced_unverified", "jobs_realized", "investment_usd_unverified"],
                    filteredEvents.map((ev) => [
                      ev.event_id,
                      ev.organization,
                      ev.headquarters_country,
                      ev.event_type,
                      ev.state,
                      ev.metro_title ?? ev.metro,
                      ev.announced_on,
                      ev.status,
                      ev.verification_status ?? "unverified",
                      ev.jobs_announced,
                      ev.jobs_realized,
                      ev.investment_usd,
                    ]),
                    { snapshotId: events.data!.snapshot_id, asOf: sel.asOf, disclaimer: "Research-only unreviewed draft register; jobs and capex are company_announced_unverified" },
                  );
                  downloadCsv("corporate-expansion-register.csv", csv);
                }}
              >
                Export Register CSV
              </button>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs pt-1">
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={intlOnly} onChange={(e) => setIntlOnly(e.target.checked)} />
              International HQ only (D3)
            </label>
            <select aria-label="Filter by status" className="control-input py-1" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All statuses</option>
              <option value="operational">Operational</option>
              <option value="under_construction">Under construction</option>
              <option value="confirmed">Confirmed</option>
              <option value="delayed">Delayed</option>
              <option value="cancelled">Canceled</option>
              <option value="reported">Reported</option>
            </select>
            <select aria-label="Filter by type" className="control-input py-1" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
              <option value="">All types</option>
              <option value="headquarters_relocation">HQ relocation</option>
              <option value="new_facility">New facility</option>
              <option value="expansion">Expansion</option>
              <option value="regional_office">Regional / R&amp;D</option>
              <option value="closure">Closure / layoff</option>
            </select>
            <select aria-label="Filter by verification" className="control-input py-1" value={verificationFilter} onChange={(e) => setVerificationFilter(e.target.value)}>
              <option value="">All source-check tiers (automated)</option>
              <option value="primary_verified">Primary source checked</option>
              <option value="secondary_verified">Secondary source checked</option>
              <option value="partially_verified">Partially checked</option>
              <option value="unverified">Unverified</option>
            </select>
            <select aria-label="Filter by sector" className="control-input py-1" value={sectorFilter} onChange={(e) => setSectorFilter(e.target.value)}>
              <option value="">All sectors</option>
              {sectors.map((sec) => (
                <option key={sec} value={sec}>
                  {sec}
                </option>
              ))}
            </select>
            <select aria-label="Sort events" className="control-input py-1" value={sortBy} onChange={(e) => setSortBy(e.target.value as typeof sortBy)}>
              <option value="announced_desc">Newest announced</option>
              <option value="announced_asc">Oldest announced</option>
              <option value="jobs_desc">Most announced jobs*</option>
              <option value="capex_desc">Largest announced capex*</option>
              <option value="org">Organization (A–Z)</option>
            </select>
            <input
              type="search"
              placeholder="Search company or city…"
              aria-label="Search company or city"
              className="control-input py-1"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        </div>

        <Async state={events} empty="No events match the current filters.">
          {() => (
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="panel lg:col-span-2 overflow-x-auto">
                <table className="data">
                  <thead>
                    <tr>
                      <th scope="col">Organization</th>
                      <th scope="col">HQ</th>
                      <th scope="col">Location</th>
                      <th scope="col">Announced</th>
                      <th scope="col">Status</th>
                      <th scope="col" className="num">Announced jobs*</th>
                      <th scope="col" className="num">Announced capex*</th>
                      <th scope="col">Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredEvents.map((ev) => {
                      const ver = VERIFICATION_BADGE[ev.verification_status ?? "unverified"] ?? VERIFICATION_BADGE.unverified;
                      return (
                        <tr
                          key={ev.event_id}
                          className={`cursor-pointer ${selectedEvent?.event_id === ev.event_id ? "bg-accent-soft/60" : ""}`}
                          onClick={() => setSelectedId(ev.event_id)}
                        >
                          <td className="font-medium">
                            <button
                              type="button"
                              aria-pressed={selectedEvent?.event_id === ev.event_id}
                              className="text-left underline decoration-line hover:decoration-accent"
                              onClick={() => setSelectedId(ev.event_id)}
                            >
                              {ev.organization}
                            </button>
                            <div className="text-[11px] text-ink-2">{ev.event_type.replaceAll("_", " ")}</div>
                          </td>
                          <td>{ev.headquarters_country ?? "—"}</td>
                          <td>
                            <div>{ev.municipality ?? ev.county}</div>
                            <div className="text-[11px] text-ink-2">{ev.metro_title ?? (ev.county ? `County ${ev.county}` : "")}</div>
                          </td>
                          <td className="tabular">{ev.announced_on}</td>
                          <td>
                            <span className={`inline-block rounded px-1.5 py-0.5 text-[11px] font-medium ${STATUS_BADGE[ev.status] ?? "bg-surface-2"}`}>
                              {ev.status.replaceAll("_", " ")}
                            </span>
                          </td>
                          <td className="num">{ev.jobs_announced !== null ? ev.jobs_announced.toLocaleString() : "—"}</td>
                          <td className="num">{fmtUsd(ev.investment_usd)}</td>
                          <td className="text-xs">
                            <div>{ev.evidence_specific ? "Specific release" : "News index only"}</div>
                            <div className={ver.cls}>
                              {ver.label.toLowerCase()}
                              {ev.evidence_accessible === false && " · link restricted"}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                <p className="border-t border-line p-2 text-[11px] text-ink-2">
                  * Company-announced, unverified estimates per D4 pending decision; audited realized figures shown separately when verified.
                </p>
              </div>

              {selectedEvent && (
                <aside className="panel p-3 text-xs space-y-2.5" aria-label="Selected event details">
                  <div>
                    <span className="text-[10px] font-bold uppercase tracking-wider text-accent">Selected Event</span>
                    <h3 className="text-sm font-semibold">{selectedEvent.organization}</h3>
                    <p className="text-ink-2">
                      {selectedEvent.municipality} · HQ: {selectedEvent.headquarters_country ?? "Unknown"} · Sector: {selectedEvent.sector ?? "—"}
                    </p>
                  </div>
                  <dl className="grid grid-cols-2 gap-1 border-t border-line pt-2">
                    <dt className="text-ink-2">Announced ({selectedEvent.date_precision}):</dt>
                    <dd className="tabular">{selectedEvent.announced_on}</dd>
                    <dt className="text-ink-2">Source check (automated):</dt>
                    <dd>{(VERIFICATION_BADGE[selectedEvent.verification_status ?? "unverified"] ?? VERIFICATION_BADGE.unverified).label}</dd>
                    <dt className="text-ink-2">Analyst review:</dt>
                    <dd>{selectedEvent.analyst_review ?? "pending"}</dd>
                    <dt className="text-ink-2">Jobs announced*:</dt>
                    <dd className="tabular">
                      {selectedEvent.jobs_announced !== null ? `${selectedEvent.jobs_announced.toLocaleString()} (unverified)` : "—"}
                    </dd>
                    <dt className="text-ink-2">Jobs realized:</dt>
                    <dd className="tabular">
                      {selectedEvent.jobs_realized !== null && selectedEvent.jobs_realized !== undefined
                        ? `${selectedEvent.jobs_realized.toLocaleString()}${selectedEvent.realized_as_of ? ` (${selectedEvent.realized_as_of})` : ""}`
                        : "Not independently verified"}
                    </dd>
                    <dt className="text-ink-2">Capex realized:</dt>
                    <dd className="tabular">
                      {selectedEvent.investment_realized_usd !== null && selectedEvent.investment_realized_usd !== undefined
                        ? fmtUsd(selectedEvent.investment_realized_usd)
                        : "Not independently verified"}
                    </dd>
                    <dt className="text-ink-2">Construction start:</dt>
                    <dd className="tabular">{selectedEvent.construction_started_on ?? "—"}</dd>
                    <dt className="text-ink-2">Opened:</dt>
                    <dd className="tabular">{selectedEvent.opened_on ?? "—"}</dd>
                    <dt className="text-ink-2">Operational:</dt>
                    <dd className="tabular">{selectedEvent.operational_on ?? "—"}</dd>
                    {selectedEvent.delayed_on && (
                      <>
                        <dt className="text-warn">Delayed:</dt>
                        <dd className="tabular">{selectedEvent.delayed_on}</dd>
                      </>
                    )}
                    {selectedEvent.cancelled_on && (
                      <>
                        <dt className="text-critical">Canceled:</dt>
                        <dd className="tabular">{selectedEvent.cancelled_on}</dd>
                      </>
                    )}
                  </dl>
                  {(selectedEvent.revision_notes || selectedEvent.delay_reason || selectedEvent.realized_source || selectedEvent.project_notes) && (
                    <p className="border-t border-line pt-2 text-ink">
                      {selectedEvent.delay_reason || selectedEvent.revision_notes || selectedEvent.realized_source || selectedEvent.project_notes}
                    </p>
                  )}

                  {eventSignalTarget && (localSignals.data || localObsList.length > 0) && (
                    <div className="rounded border border-line bg-surface-2 p-2 space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-ink">Local Market Context</span>
                        <Link
                          href={sel.href("/explore/", { geo: `${eventSignalTarget.type}:${eventSignalTarget.id}` })}
                          className="text-accent underline"
                        >
                          Open profile →
                        </Link>
                      </div>
                      {localSignals.data?.data?.home_price_momentum && (
                        <p className="text-ink-2">
                          FHFA 4Q HPI change:{" "}
                          <strong className="text-ink tabular">
                            {formatGrowth(localSignals.data.data.home_price_momentum.four_quarter_change)}
                          </strong>{" "}
                          ({localSignals.data.data.home_price_momentum.period_end})
                        </p>
                      )}
                      {localSignals.data?.data?.trends?.slice(0, 2).map((t) => (
                        <p key={t.signal} className="text-ink-2">
                          {metrics.name(t.metric_code)}:{" "}
                          <strong className="text-ink tabular">
                            {formatValue(t.latest?.value, metrics.byCode[t.metric_code]?.unit)}
                          </strong>{" "}
                          ({t.latest?.period_label})
                        </p>
                      ))}
                      {pickLocal("qcew_employment") && (
                        <p className="text-ink-2">
                          Local covered jobs (QCEW):{" "}
                          <strong className="text-ink tabular">{formatValue(pickLocal("qcew_employment")?.value, "jobs")}</strong>
                          {selectedEvent.jobs_announced && pickLocal("qcew_employment")?.value ? (
                            <span className="ml-1">
                              ({((100 * selectedEvent.jobs_announced) / pickLocal("qcew_employment")!.value!).toFixed(1)}% of baseline)
                            </span>
                          ) : null}
                        </p>
                      )}
                      {pickLocal("qcew_avg_annual_pay") && (
                        <p className="text-ink-2">
                          Avg annual pay (QCEW):{" "}
                          <strong className="text-ink tabular">{formatValue(pickLocal("qcew_avg_annual_pay")?.value, "usd_nominal")}</strong>
                        </p>
                      )}
                      {pickLocal("bls_unemployment_rate", "monthly") && (
                        <p className="text-ink-2">
                          Unemployment (LAUS):{" "}
                          <strong className="text-ink tabular">{formatValue(pickLocal("bls_unemployment_rate", "monthly")?.value, "percent")}</strong>
                        </p>
                      )}
                      {pickLocal("bps_units_total") && (
                        <p className="text-ink-2">
                          Annual permits (BPS):{" "}
                          <strong className="text-ink tabular">{formatValue(pickLocal("bps_units_total")?.value, "housing_units")}</strong>
                        </p>
                      )}
                      <p className="text-[10px] text-ink-2 italic">Descriptive local labor &amp; housing context only; not causal attribution.</p>
                    </div>
                  )}

                  <div className="border-t border-line pt-2">
                    <p className="font-semibold">Primary source attribution</p>
                    <ul className="mt-1 list-disc space-y-1 pl-4">
                      {selectedEvent.evidence.map((e) => (
                        <li key={`${e.url}-${e.published_on}`}>
                          <a href={e.url} target="_blank" rel="noreferrer" className="text-accent underline">
                            {e.publisher_name ?? e.source_type}
                          </a>{" "}
                          ({e.published_on}
                          {e.accessibility_status ? ` · ${e.accessibility_status.replaceAll("_", " ")}` : ""}
                          {e.http_status ? ` HTTP ${e.http_status}` : ""})
                        </li>
                      ))}
                    </ul>
                  </div>
                </aside>
              )}
            </div>
          )}
        </Async>
      </section>
    </div>
  );
}
