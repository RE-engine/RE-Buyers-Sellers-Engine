"use client";

import Link from "next/link";
import { useState } from "react";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { formatDate, formatValue, sourceName } from "@/lib/format";
import { useSelection, type GeoRef } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, GeoIndicesData, GeoIndexEntry } from "@/types/api";

function IndexCard({ idx }: { idx: GeoIndexEntry }) {
  const [open, setOpen] = useState(false);
  const hasScore = idx.score !== null;
  const lo = idx.sensitivity_range?.[0];
  const hi = idx.sensitivity_range?.[1];

  return (
    <article className="panel p-3 space-y-2" aria-label={idx.label}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-1.5">
            <h3 className="text-xs font-bold uppercase tracking-wider text-ink">{idx.label}</h3>
            <span className="rounded border border-warn/50 bg-warn-soft px-1 py-0.5 text-[10px] font-semibold text-warn">
              Experimental
            </span>
          </div>
          <p className="mt-0.5 text-[11px] text-ink-2">{idx.question}</p>
        </div>
        <div className="text-right shrink-0">
          <p className={`text-xl font-semibold tabular ${hasScore ? "text-ink" : "text-na"}`}>
            {hasScore ? idx.score!.toFixed(1) : "Unavailable"}
          </p>
          {idx.rank !== null && (
            <p className="text-[11px] font-mono text-ink-2">
              Rank #{idx.rank} / {idx.of}
            </p>
          )}
        </div>
      </div>

      {hasScore && (
        <div className="space-y-1">
          <div className="relative h-2.5 w-full rounded bg-surface-2 border border-line" aria-hidden="true">
            {lo != null && hi != null && (
              <div
                className="absolute top-0 bottom-0 bg-accent/25"
                style={{ left: `${Math.max(0, lo)}%`, width: `${Math.max(1, hi - lo)}%` }}
              />
            )}
            <div className="h-full rounded-l bg-series-1" style={{ width: `${Math.min(100, Math.max(0, idx.score!))}%` }} />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-ink-2 tabular">
            <span>
              Sensitivity range: {lo != null && hi != null ? `${lo.toFixed(1)}–${hi.toFixed(1)}` : "—"}
              {idx.component_spread != null && ` · Spread: ${idx.component_spread.toFixed(1)}`}
            </span>
            <span>
              {idx.components_used ?? 0}/{idx.components_needed ?? "—"} min components
            </span>
          </div>
        </div>
      )}

      {!hasScore && idx.missing_reason && (
        <p className="text-[11px] text-ink-2">Reason: {idx.missing_reason.replaceAll("_", " ")}</p>
      )}
      {idx.validation?.status === "experimental_evidence" && idx.validation.spearman && (
        <p className="text-[10px] text-ink-2 tabular">
          Spearman ρ {idx.validation.spearman.mean.toFixed(2)} (vs momentum {idx.validation.baseline_momentum?.mean.toFixed(2) ?? "—"}) · descriptive only
        </p>
      )}
      {idx.limitations && idx.limitations.length > 0 && (
        <p className="text-[10px] text-ink-2 italic">{idx.limitations[0]}</p>
      )}

      {(idx.components?.length || idx.parts?.length) && (
        <div>
          <button
            type="button"
            className="text-[11px] text-accent underline"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? "Hide underlying evidence" : "Inspect underlying components"}
          </button>
          {open && idx.components && (
            <div className="mt-2 overflow-x-auto">
              <table className="data">
                <thead>
                  <tr>
                    <th scope="col">Component</th>
                    <th scope="col" className="num">Dir</th>
                    <th scope="col" className="num">Value</th>
                    <th scope="col" className="num">Pct.</th>
                    <th scope="col">Period / Source</th>
                  </tr>
                </thead>
                <tbody>
                  {idx.components.map((c) => (
                    <tr key={c.component}>
                      <td>
                        <span className="font-medium text-ink">{c.label ?? c.component.replaceAll("_", " ")}</span>
                        {c.unavailable && <span className="block text-[10px] text-warn">Unavailable: {c.unavailable}</span>}
                      </td>
                      <td className="num font-mono">{c.direction > 0 ? "+1" : "−1"}</td>
                      <td className="num">{c.unavailable ? "Unavailable" : formatValue(c.value, c.unit)}</td>
                      <td className="num">{c.percentile != null ? c.percentile.toFixed(1) : "—"}</td>
                      <td className="text-[11px] text-ink-2">
                        {c.period ? `${c.period} · ${(c.sources ?? []).map(sourceName).join(", ")}` : "—"}
                        {c.available_from && ` (avail. ${formatDate(c.available_from)})`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {open && idx.parts && (
            <ul className="mt-2 space-y-1 text-[11px] text-ink-2">
              {idx.parts.map((p) => (
                <li key={p.index} className="flex justify-between border-b border-line/50 py-0.5">
                  <span>{p.index.replaceAll("_", " ")} ({p.direction > 0 ? "+" : "−"})</span>
                  <span className="font-mono text-ink">{p.score !== null ? p.score.toFixed(1) : "Unavailable"}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </article>
  );
}

export function GeoIndicesPanel({ geo }: { geo: GeoRef }) {
  const sel = useSelection();
  const supported = geo.type === "county" || geo.type === "metro";
  const res = useApi<Envelope<GeoIndicesData>>(
    supported ? apiUrl(`/geographies/${geo.type}/${geo.id}/indices`, sel.apiParams) : null,
  );

  if (!supported) {
    return (
      <Notice kind="info" title="Indices cover counties and metro areas">
        Experimental market indices are computed across U.S. counties and 2023 OMB metropolitan CBSAs only.
      </Notice>
    );
  }

  if (res.loading) {
    return (
      <div role="status" className="loading-state text-xs text-ink-2">
        Loading experimental market indices…
      </div>
    );
  }

  if (res.error) {
    if (res.error.status === 404) {
      return (
        <Notice kind="info" title="Experimental indices unavailable for this view">
          {res.error.code === "http_error" || res.error.code === "not_found"
            ? "The `/api/v1/geographies/{type}/{id}/indices` endpoint is not active on the running backend yet (documented on branch `alex/backend-intelligence`)."
            : res.error.message}
        </Notice>
      );
    }
    return <Notice kind="error" title={`Indices unavailable (${res.error.code})`}>{res.error.message}</Notice>;
  }

  if (!res.data) return null;
  const d = res.data.data;

  return (
    <section className="space-y-3" aria-label="Experimental market indices">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
            Experimental Descriptive Indices — {d.name ?? d.geo_id}
          </h2>
          <p className="text-xs text-ink-2">
            Equal-weighted percentile ranks (0–100) among {geo.type === "metro" ? "metros" : "counties"}. Descriptive only; not a forecast.
            {d.flags.includes("small_population") && (
              <span className="ml-2 rounded border border-warn/50 bg-warn-soft px-1.5 py-0.5 text-[10px] font-semibold text-warn">
                Small population (&lt;10,000)
              </span>
            )}
          </p>
        </div>
        <Link href={sel.href("/indices/", { idx_geo: geo.type })} className="text-xs text-accent underline">
          Compare in Index Screener →
        </Link>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        {d.indices.map((idx) => (
          <IndexCard key={idx.index} idx={idx} />
        ))}
      </div>
      <QualityNotice notes={res.data.notes} attribution={res.data.attribution} snapshotId={res.data.snapshot_id} />
    </section>
  );
}
