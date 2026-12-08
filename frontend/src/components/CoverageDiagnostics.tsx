"use client";

import { useMemo, useState } from "react";
import { Async } from "@/components/Async";
import { buildCsv, downloadCsv } from "@/lib/export";
import { formatDate, GEO_TYPE_LABEL, sourceName } from "@/lib/format";
import { apiUrl, useApi } from "@/services/api";
import type { CoverageDiagnostics as Diag, CoverageDiagnosticsRow, Envelope } from "@/types/api";

const CLASS_LABEL: Record<string, string> = {
  absent_from_source: "not in the source's files",
  published_without_value: "published without a value",
  newer_code_absent: "newer code (e.g. CT planning region) absent",
  retired_code: "retired code",
  non_standard_code: "not a Census county code",
  puerto_rico: "Puerto Rico",
  territory: "territory",
};

function gapTitle(g: NonNullable<CoverageDiagnosticsRow["county_gaps"]>): string {
  const lines = [`${g.current_50_dc_with_value.toLocaleString()} of ${g.current_50_dc_expected.toLocaleString()} current counties`];
  for (const [k, n] of Object.entries(g.missing_by_class)) lines.push(`${CLASS_LABEL[k] ?? k}: ${n.toLocaleString()}`);
  if (g.absence_reason) lines.push(`Why absent: ${g.absence_reason}`);
  if (g.absent_examples.length) lines.push(`e.g. ${g.absent_examples.slice(0, 6).join(", ")}`);
  return lines.join("\n");
}

const pct = (v: number | null) => (v === null ? "—" : `${(v * 100).toFixed(1)}%`);

function shareClass(v: number | null): string {
  if (v === null) return "text-na";
  if (v >= 0.95) return "text-good";
  if (v >= 0.5) return "text-ink";
  return "text-warn";
}

/** Nationwide coverage by source and geography type (GET /coverage/diagnostics). Missing is never shown as zero. */
export function CoverageDiagnostics({ snapshot }: { snapshot: string | null }) {
  const state = useApi<Envelope<Diag>>(apiUrl("/coverage/diagnostics", { snapshot_id: snapshot }));
  const [gaps, setGaps] = useState(false);

  return (
    <section className="panel overflow-hidden" aria-labelledby="cov-diag-title">
      <div className="panel-header flex-wrap gap-2">
        <div>
          <h2 id="cov-diag-title" className="panel-title">
            Nationwide coverage diagnostics by source and geography
          </h2>
          <p className="text-[11px] text-ink-2">
            Geographies with a value against the boundary vintage&apos;s full list (including Puerto Rico where listed). Missing values are
            null with a reason, never zero.
          </p>
        </div>
        <label className="flex items-center gap-1.5 text-xs text-ink-2">
          <input type="checkbox" checked={gaps} onChange={(e) => setGaps(e.target.checked)} />
          Only below 95%
        </label>
      </div>
      <Async state={state}>
        {(env) => <DiagnosticsBody env={env} gapsOnly={gaps} />}
      </Async>
    </section>
  );
}

function DiagnosticsBody({ env, gapsOnly }: { env: Envelope<Diag>; gapsOnly: boolean }) {
  const rows = useMemo(
    () => env.data.sources.filter((r) => !gapsOnly || r.coverage_share === null || r.coverage_share < 0.95),
    [env.data.sources, gapsOnly],
  );
  const exportCsv = () => {
    const cols: (keyof CoverageDiagnosticsRow)[] = [
      "source_id", "geo_type", "headline_vintage", "expected_geographies", "geographies_with_value", "coverage_share",
      "coverage_share_latest", "earliest_period_end", "latest_period_end", "observations", "missing_observations",
      "suppressed_observations", "derived_observations", "cv_reliable", "cv_use_caution", "cv_unreliable", "reliability",
      "first_published_at", "latest_published_at", "releases",
    ];
    downloadCsv(
      `coverage_diagnostics_${env.snapshot_id}.csv`,
      buildCsv([...cols, "missing_by_reason", "current_50_dc_share", "county_missing_by_class", "snapshot_id"], env.data.sources.map((r) => [
        ...cols.map((c) => r[c] as string | number | null),
        Object.entries(r.missing_by_reason).map(([k, n]) => `${k}=${n}`).join(";"),
        r.county_gaps?.current_50_dc_share ?? null,
        Object.entries(r.county_gaps?.missing_by_class ?? {}).map(([k, n]) => `${k}=${n}`).join(";"),
        env.snapshot_id,
      ])),
    );
  };

  return (
    <>
      <div className="flex justify-end px-3 pt-2">
        <button type="button" className="btn-terminal border-accent bg-accent-soft text-xs font-semibold" onClick={exportCsv}>
          Export CSV
        </button>
      </div>
      <div className="overflow-x-auto">
        <table className="data" data-testid="coverage-diagnostics">
          <caption className="sr-only">Coverage by source and geography type for snapshot {env.snapshot_id}</caption>
          <thead>
            <tr>
              <th scope="col">Source</th>
              <th scope="col">Geography</th>
              <th scope="col">Boundary vintage</th>
              <th scope="col" className="num">With value / expected</th>
              <th scope="col" className="num">Share</th>
              <th scope="col" className="num">
                <abbr title="Geographies with a value in the newest period of that vintage">Newest period share</abbr>
              </th>
              <th scope="col" className="num">
                <abbr title="Counties only: share of the 3,144 current counties of the 50 states and DC with a value. Puerto Rico, territories, retired and non-standard codes are excluded.">
                  Current counties
                </abbr>
              </th>
              <th scope="col">Periods</th>
              <th scope="col" className="num">Missing (suppressed)</th>
              <th scope="col">Reliability</th>
              <th scope="col">Latest published</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.source_id}-${r.geo_type}`}>
                <th scope="row" className="wrap-anywhere font-normal" title={r.source_id}>{sourceName(r.source_id)}</th>
                <td>{GEO_TYPE_LABEL[r.geo_type] ?? r.geo_type}</td>
                <td><code>{r.headline_vintage ?? "—"}</code>{r.boundary_vintages.length > 1 && <span className="text-ink-2"> +{r.boundary_vintages.length - 1}</span>}</td>
                <td className="num">
                  {r.geographies_with_value?.toLocaleString() ?? "—"} / {r.expected_geographies?.toLocaleString() ?? "—"}
                </td>
                <td className={`num font-semibold ${shareClass(r.coverage_share)}`}>{pct(r.coverage_share)}</td>
                <td className={`num ${shareClass(r.coverage_share_latest)}`}>{pct(r.coverage_share_latest)}</td>
                <td
                  className={`num ${r.county_gaps ? shareClass(r.county_gaps.current_50_dc_share) : "text-ink-2"}`}
                  title={r.county_gaps ? gapTitle(r.county_gaps) : undefined}
                >
                  {r.county_gaps ? pct(r.county_gaps.current_50_dc_share) : "—"}
                </td>
                <td className="whitespace-nowrap">
                  {r.earliest_period_end ? `${r.earliest_period_end.slice(0, 4)}–${r.latest_period_end?.slice(0, 7)}` : "No values"}
                </td>
                <td
                  className="num"
                  title={Object.entries(r.missing_by_reason).map(([k, n]) => `${k.replaceAll("_", " ")}: ${n.toLocaleString()}`).join("\n") || undefined}
                >
                  {r.missing_observations.toLocaleString()}
                  {r.suppressed_observations > 0 && <span className="text-ink-2"> ({r.suppressed_observations.toLocaleString()})</span>}
                </td>
                <td>{r.reliability === "not_graded" ? <span className="text-ink-2">No MOE</span> : r.reliability === "graded"
                  ? `${pct(r.cv_unreliable / (r.cv_reliable + r.cv_use_caution + r.cv_unreliable))} CV>30%`
                  : <span className="text-warn">Mostly CV&gt;30%</span>}</td>
                <td>{r.latest_published_at ? formatDate(r.latest_published_at) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {env.data.not_in_snapshot.length > 0 && (
        <div className="border-t border-line px-3 py-2 text-xs">
          <h3 className="font-semibold">Registered sources not in this snapshot</h3>
          <ul className="mt-1 grid gap-x-4 gap-y-0.5 sm:grid-cols-2">
            {env.data.not_in_snapshot.map((a) => (
              <li key={a.source_id}>
                <code>{a.source_id}</code> <span className="text-ink-2">— {a.status ?? "status not recorded"}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <ul className="list-disc space-y-0.5 border-t border-line px-6 py-2 text-[11px] text-ink-2">
        {env.notes.map((n) => <li key={n}>{n}</li>)}
      </ul>
    </>
  );
}
