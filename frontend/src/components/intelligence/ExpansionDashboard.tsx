"use client";

import { useState } from "react";
import { Async } from "@/components/Async";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope } from "@/types/api";
import type {
  EventStudyResponse,
  ExpansionEventItem,
  ExpansionListResponse,
  ExpansionSummaryResponse,
} from "@/types/intelligence";
import { EventStudyChart } from "./EventStudyChart";

const STATUS_BADGE: Record<string, string> = {
  operational: "bg-[#e7f6ea] text-good",
  under_construction: "bg-accent-soft text-accent",
  confirmed: "bg-accent-soft text-accent",
  delayed: "bg-warn-soft text-warn",
  cancelled: "bg-critical-soft text-critical",
  withdrawn: "bg-critical-soft text-critical",
  reported: "bg-page text-ink-2",
  corroborated: "bg-page text-ink",
};

const fmtUsd = (v: number | null) => {
  if (v === null) return "—";
  if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
  if (v >= 1e6) return `$${(v / 1e6).toFixed(1)}M`;
  return `$${v.toLocaleString()}`;
};

export function ExpansionDashboard() {
  const sel = useSelection();
  const [intlOnly, setIntlOnly] = useState(true);
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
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

  const selectedEvent: ExpansionEventItem | null =
    events.data?.data.events.find((e) => e.event_id === selectedId) ?? events.data?.data.events[0] ?? null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-xl font-semibold">Corporate Expansion Intelligence</h1>
        <span className="rounded bg-warn-soft px-2 py-0.5 text-xs font-semibold text-warn">Research-only · Owner gates D1–D5 open</span>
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
              <div className="rounded-lg border border-line bg-surface p-3">
                <p className="text-xs text-ink-2">Recorded events ({env.data.scope})</p>
                <p className="mt-1 text-2xl font-semibold tabular">{s.total_events}</p>
                <p className="mt-0.5 text-xs text-ink-2">
                  {s.international_events} international · {s.domestic_events} domestic
                  {s.closure_events ? ` · ${s.closure_events} closure` : ""}
                  {env.data.evidence_specific_events !== undefined && ` · ${env.data.evidence_specific_events} primary release`}
                  {env.data.evidence_accessible_events !== undefined && ` (${env.data.evidence_accessible_events} HTTP 200)`}
                </p>
              </div>
              <div className="rounded-lg border border-line bg-surface p-3">
                <p className="text-xs text-ink-2">Geographic coverage</p>
                <p className="mt-1 text-2xl font-semibold tabular">{s.unique_metros} metros</p>
                <p className="mt-0.5 text-xs text-ink-2">{s.unique_counties} counties · {Object.keys(s.by_headquarters_country).length} HQ countries</p>
              </div>
              <div className="rounded-lg border border-line bg-surface p-3">
                <p className="text-xs text-ink-2">Lifecycle adjustments</p>
                <p className="mt-1 text-2xl font-semibold tabular">{s.delayed_or_cancelled_history_count}</p>
                <p className="mt-0.5 text-xs text-ink-2">
                  Delayed/canceled history · {s.revised_events} revised scope
                </p>
              </div>
              <div className="rounded-lg border border-line bg-surface p-3">
                <p className="text-xs text-ink-2">Median lag to operational</p>
                <p className="mt-1 text-2xl font-semibold tabular">
                  {s.median_days_to_operational !== null ? `${Math.round(s.median_days_to_operational)} d` : "—"}
                </p>
                <p className="mt-0.5 text-xs text-ink-2">
                  {s.observations_with_operational_date} events with observed operational date
                </p>
              </div>
            </section>
          );
        }}
      </Async>

      <section className="rounded-lg border border-line bg-surface p-4 space-y-3" aria-label="Event study">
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
              <select className="rounded border border-axis bg-surface px-2 py-1" value={panelName} onChange={(e) => setPanelName(e.target.value)}>
                <option value="fhfa_metro_quarterly">FHFA Metro HPI (Quarterly)</option>
                <option value="fhfa_county_annual">FHFA County HPI (Annual)</option>
                <option value="pep_metro_v2019">PEP Metro Population (v2019)</option>
                <option value="pep_metro_v2025">PEP Metro Population (v2025)</option>
              </select>
            </label>
            <label className="flex items-center gap-1">
              Matching
              <select className="rounded border border-axis bg-surface px-2 py-1" value={matching} onChange={(e) => setMatching(e.target.value)}>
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
                  <div className="rounded border border-line p-2">
                    <span className="text-ink-2">Evaluated events</span>
                    <p className="text-sm font-semibold tabular">{d.n_events} ({d.excluded.length} excluded)</p>
                  </div>
                  <div className="rounded border border-line p-2">
                    <span className="text-ink-2">Mean abnormal diff</span>
                    <p className="text-sm font-semibold tabular">
                      {d.mean_abnormal_pct !== null ? `${d.mean_abnormal_pct > 0 ? "+" : ""}${d.mean_abnormal_pct.toFixed(2)}%` : "—"}
                    </p>
                  </div>
                  <div className="rounded border border-line p-2">
                    <span className="text-ink-2">Randomization p-value</span>
                    <p className="text-sm font-semibold tabular">{d.p_value !== null ? d.p_value.toFixed(4) : "—"}</p>
                    {d.calendar_clustered_p_value !== undefined && d.calendar_clustered_p_value !== null && (
                      <span className="text-[11px] text-ink-2 tabular">
                        Cluster p={d.calendar_clustered_p_value.toFixed(4)}
                      </span>
                    )}
                  </div>
                  <div className="rounded border border-line p-2">
                    <span className="text-ink-2">Pre-trend p-value</span>
                    <p className="text-sm font-semibold tabular">{d.pre_trend_p_value !== null ? d.pre_trend_p_value.toFixed(4) : "—"}</p>
                  </div>
                  <div className="rounded border border-line p-2">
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
                  <div className="rounded border border-line p-2.5">
                    <p className="font-semibold">Out-of-sample predictive usefulness</p>
                    <p className="mt-1 text-ink-2">
                      Verdict: <strong className="text-ink">{d.predictive_usefulness.verdict.replaceAll("_", " ")}</strong> ·{" "}
                      Evaluated folds: {d.predictive_usefulness.evaluated_events}
                      {d.predictive_usefulness.mae_improvement_pct !== null && (
                        <> · MAE delta: {d.predictive_usefulness.mae_improvement_pct}%</>
                      )}
                    </p>
                  </div>
                  <div className="rounded border border-line p-2.5">
                    <p className="font-semibold">Robustness & Sensitivity</p>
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
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold">Draft announcement register (unreviewed)</h2>
            <p className="text-xs text-ink-2">
              Distinguishes announcement date from construction, opening, operational, delay and cancellation milestones. Compiled
              without analyst review: where the evidence is only a publisher&apos;s news index, the event is unchecked (owner decision D1).
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <label className="flex items-center gap-1">
              <input type="checkbox" checked={intlOnly} onChange={(e) => setIntlOnly(e.target.checked)} />
              International HQ only (D3)
            </label>
            <select aria-label="Filter by status" className="rounded border border-axis bg-surface px-2 py-1" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">All statuses</option>
              <option value="operational">Operational</option>
              <option value="under_construction">Under construction</option>
              <option value="confirmed">Confirmed</option>
              <option value="delayed">Delayed</option>
              <option value="cancelled">Canceled</option>
              <option value="reported">Reported</option>
            </select>
            <select aria-label="Filter by type" className="rounded border border-axis bg-surface px-2 py-1" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
              <option value="">All types</option>
              <option value="headquarters_relocation">HQ relocation</option>
              <option value="new_facility">New facility</option>
              <option value="expansion">Expansion</option>
              <option value="regional_office">Regional / R&amp;D</option>
              <option value="closure">Closure / layoff</option>
            </select>
            <input
              type="search"
              placeholder="Search company or city…"
              aria-label="Search company or city"
              className="rounded border border-axis bg-surface px-2 py-1"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
        </div>

        <Async state={events} empty="No events match the current filters.">
          {(env) => (
            <div className="grid gap-4 lg:grid-cols-3">
              <div className="lg:col-span-2 overflow-x-auto rounded-lg border border-line bg-surface">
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
                    {env.data.events.map((ev) => (
                      <tr
                        key={ev.event_id}
                        className={`cursor-pointer ${selectedEvent?.event_id === ev.event_id ? "bg-accent-soft/50" : "hover:bg-page"}`}
                        onClick={() => setSelectedId(ev.event_id)}
                      >
                        <td className="font-medium">
                          <button
                            type="button"
                            aria-pressed={selectedEvent?.event_id === ev.event_id}
                            className="text-left underline decoration-line hover:decoration-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                            onClick={() => setSelectedId(ev.event_id)}
                          >
                            {ev.organization}
                          </button>
                          <div className="text-xs text-ink-2">{ev.event_type.replaceAll("_", " ")}</div>
                        </td>
                        <td>{ev.headquarters_country ?? "—"}</td>
                        <td>
                          <div>{ev.municipality ?? ev.county}</div>
                          <div className="text-xs text-ink-2">{ev.metro_title ?? (ev.county ? `County ${ev.county}` : "")}</div>
                        </td>
                        <td className="tabular">{ev.announced_on}</td>
                        <td>
                          <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-medium ${STATUS_BADGE[ev.status] ?? "bg-page"}`}>
                            {ev.status.replaceAll("_", " ")}
                          </span>
                        </td>
                        <td className="num">{ev.jobs_announced !== null ? ev.jobs_announced.toLocaleString() : "—"}</td>
                        <td className="num">{fmtUsd(ev.investment_usd)}</td>
                        <td className="text-xs">
                          <div>{ev.evidence_specific ? "Specific release" : "News index only"}</div>
                          <div className="text-ink-2">
                            {(ev.verification_status ?? "unverified").replaceAll("_", " ")}
                            {ev.evidence_accessible === false && " · link restricted"}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="p-2 text-xs text-ink-2">* Company-announced, unverified estimates per D4 pending decision; audited realized figures shown separately when verified.</p>
              </div>

              {selectedEvent && (
                <aside className="rounded-lg border border-line bg-surface p-3 text-xs space-y-2" aria-label="Selected event details">
                  <h3 className="text-sm font-semibold">{selectedEvent.organization}</h3>
                  <p className="text-ink-2">
                    {selectedEvent.municipality} · HQ: {selectedEvent.headquarters_country ?? "Unknown"} · Sector: {selectedEvent.sector ?? "—"}
                  </p>
                  <dl className="grid grid-cols-2 gap-1 border-t border-line pt-2">
                    <dt className="text-ink-2">Announced ({selectedEvent.date_precision}):</dt>
                    <dd className="tabular">{selectedEvent.announced_on}</dd>
                    <dt className="text-ink-2">Verification:</dt>
                    <dd>{(selectedEvent.verification_status ?? "unverified").replaceAll("_", " ")}</dd>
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
