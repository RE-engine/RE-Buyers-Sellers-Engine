"use client";

import { useId, useState, type ReactNode } from "react";
import { useMetrics } from "./Async";
import { ReliabilityBadge } from "./MetricCard";
import {
  formatChange,
  formatDate,
  formatMoe,
  formatObservationValue,
  formatSignedPercent,
  formatValue,
  GEO_TYPE_LABEL,
  missingReasonText,
  productName,
  reliabilityOf,
  sourceName,
} from "@/lib/format";
import { compareLatest, isRateUnit, latestSegment, sparkPoints } from "@/lib/kpi";
import type { GeoRef } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Envelope, EvidenceClass, MetricDef, Observation, Series } from "@/types/api";

const EV_SHORT: Record<EvidenceClass, string> = {
  observed: "Observed",
  proxy: "Proxy",
  derived: "Derived",
  model_estimate: "Model est.",
  forecast: "Forecast",
  scenario: "Scenario",
};

/** Accessible tooltip: shown on hover and on keyboard focus; the text is also the accessible description. */
export function Tip({ label, children, className = "" }: { label: ReactNode; children: ReactNode; className?: string }) {
  const id = useId();
  return (
    <span className={`tip ${className}`} tabIndex={0} aria-describedby={id}>
      {label}
      <span role="tooltip" id={id} className="tip-body">
        {children}
      </span>
    </span>
  );
}

/** Evidence class from the metric registry (configs/metrics.yaml `evidence`), with its interpretation limits. */
export function EvidenceBadge({ code, cls }: { code?: string; cls?: EvidenceClass }) {
  const def = useMetrics().byCode[code ?? ""] as MetricDef | undefined;
  const c = cls ?? def?.evidence_class;
  if (!c) return null;
  return (
    <Tip label={<span className="ev" data-class={c}>{EV_SHORT[c]}</span>}>
      <strong>{def?.evidence_label ?? EV_SHORT[c]}.</strong> {def?.evidence_note}
      {def?.proxy_for && <> Used here as an indirect signal of {def.proxy_for}.</>}
      {def?.not_a_measure_of && <> Not a measure of {def.not_a_measure_of}.</>}
    </Tip>
  );
}

/** Why a value is absent, stated precisely: not published at this level, suppressed, or not in the snapshot. */
export function Availability({ code, geo, obs }: { code: string; geo: GeoRef; obs?: Observation }) {
  const def = useMetrics().byCode[code] as MetricDef | undefined;
  if (obs && obs.value === null) {
    return (
      <Tip label={<span className="avail" data-kind="missing">Unavailable</span>}>
        {missingReasonText(obs.missing_reason)} ({obs.period_label}, {productName(obs.product)}).
      </Tip>
    );
  }
  const levels = def?.geographies ?? null;
  if (levels && !levels.includes(geo.type)) {
    return (
      <Tip label={<span className="avail" data-kind="geo">Not published for {GEO_TYPE_LABEL[geo.type]?.toLowerCase() ?? geo.type}</span>}>
        {sourceName(def?.source ?? "")} publishes this for: {levels.map((l) => GEO_TYPE_LABEL[l] ?? l).join(", ")}. Select one of those levels to see a
        value. It is not shown as zero.
      </Tip>
    );
  }
  return (
    <Tip label={<span className="avail" data-kind="missing">No observation</span>}>
      This snapshot has no observation for this {GEO_TYPE_LABEL[geo.type]?.toLowerCase() ?? "geography"}: the source may not publish it at this level, or the
      release is not ingested. See Data coverage for the gaps by geography.
    </Tip>
  );
}

/**
 * One metric in a research section: label, evidence class, value with MOE, period and source. The provenance
 * (metric code, release, publication and availability dates, caveat) opens inline. Missing values say why.
 */
export function MetricRow({ code, label, obs, geo, scope }: { code: string; label?: string; obs?: Observation; geo: GeoRef; scope?: string }) {
  const metrics = useMetrics();
  const def = metrics.byCode[code] as MetricDef | undefined;
  const [open, setOpen] = useState(false);
  const name = label ?? metrics.name(code);
  const has = obs && obs.value !== null;
  const grade = obs ? reliabilityOf(obs.quality_flags, obs.value, obs.moe) : null;
  return (
    <div className="mrow" data-metric={code}>
      <div className="min-w-0">
        <button type="button" className="mlabel hover:underline" aria-expanded={open} onClick={() => setOpen((v) => !v)} title="Show provenance">
          {name}
        </button>{" "}
        <EvidenceBadge code={code} />
      </div>
      <div className="flex items-baseline justify-end gap-1.5">
        {has ? (
          <>
            <span className="mvalue">{formatObservationValue(obs.value, obs.unit, obs.quality_flags, obs.metric_code)}</span>
            {obs.moe != null && <span className="text-[11px] text-ink-2 tabular">{formatMoe(obs.moe, obs.unit)}</span>}
          </>
        ) : (
          <Availability code={code} geo={geo} obs={obs} />
        )}
      </div>
      {obs && (
        <p className="msub">
          {obs.period_label} · {productName(obs.product)} · {sourceName(obs.source_id)}
          {scope && ` · ${scope}`}
          {grade && grade !== "reliable" && (
            <>
              {" "}
              · <ReliabilityBadge grade={grade} />
            </>
          )}
        </p>
      )}
      {open && (
        <div className="prov">
          <code>{code}</code>
          {obs && (
            <>
              {" "}
              · release <code>{obs.release_id}</code> · published {formatDate(obs.published_at)} · available {formatDate(obs.available_from)}
            </>
          )}
          {def?.universe && <> · universe: {def.universe}</>}
          {def?.unit && <> · unit: {def.unit}</>}
          {def?.caveat && <p className="mt-1">Limitation: {def.caveat}</p>}
          {def?.not_a_measure_of && <p className="mt-1">Not a measure of {def.not_a_measure_of}.</p>}
          {obs?.missing_reason && <p className="mt-1">Missing: {missingReasonText(obs.missing_reason)}</p>}
        </div>
      )}
    </div>
  );
}

function Sparkline({ pts, label }: { pts: { t: number; v: number }[]; label: string }) {
  const W = 200;
  const H = 26;
  const [t0, t1] = [pts[0].t, pts[pts.length - 1].t];
  const vs = pts.map((p) => p.v);
  const [lo, hi] = [Math.min(...vs), Math.max(...vs)];
  const x = (t: number) => (t1 === t0 ? W / 2 : ((t - t0) / (t1 - t0)) * (W - 4) + 2);
  const y = (v: number) => (hi === lo ? H / 2 : H - 3 - ((v - lo) / (hi - lo)) * (H - 6));
  const d = pts.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join("");
  const last = pts[pts.length - 1];
  return (
    <svg className="spark" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label={label}>
      <path d={d} fill="none" stroke="var(--color-ink)" strokeWidth="1.25" vectorEffect="non-scaling-stroke" />
      <circle cx={x(last.t)} cy={y(last.v)} r="2" fill="var(--color-ink)" />
    </svg>
  );
}

export interface KpiSpec {
  code: string;
  label: string;
  category?: string;
  /** Use this geography instead of the selected one (national-only sources). */
  geo?: GeoRef;
  /** Preferred survey product (ACS 1- or 5-year), to match the profile. */
  product?: string | null;
}

const TEN_YEARS_AGO = new Date(Date.now() - 10.5 * 365.25 * 86_400_000).toISOString().slice(0, 10);

/**
 * KPI tile: current value, comparable previous value, absolute and relative change, observation period, a sparkline of
 * up to ten years when at least four real observations exist, source, evidence class and release date.
 */
export function KpiCard({ spec, geo, apiParams }: { spec: KpiSpec; geo: GeoRef; apiParams: Record<string, string | null | undefined> }) {
  const g = spec.geo ?? geo;
  const metrics = useMetrics();
  const def = metrics.byCode[spec.code] as MetricDef | undefined;
  const series = useApi<Envelope<Series>>(
    apiUrl(`/geographies/${g.type}/${g.id}/series`, { metric: spec.code, category: spec.category ?? "", period_from: TEN_YEARS_AGO, ...apiParams }),
  );
  const seg = series.data ? (latestSegment(series.data.data.segments, spec.product) ?? latestSegment(series.data.data.segments)) : null;
  const cmp = seg ? compareLatest(seg) : null;
  const spark = seg ? sparkPoints(seg) : null;
  const unit = seg?.unit ?? def?.unit ?? "";
  const scope = spec.geo && (spec.geo.type !== geo.type || spec.geo.id !== geo.id) ? `${GEO_TYPE_LABEL[spec.geo.type]} value` : null;

  return (
    <article className="kpi" aria-label={spec.label} data-metric={spec.code}>
      <div className="kpi-label">
        <span>{spec.label}</span>
        <EvidenceBadge code={spec.code} />
      </div>
      {series.loading && !series.data ? (
        <p className="kpi-value na" role="status">
          Loading…
        </p>
      ) : cmp ? (
        <>
          <p className="kpi-value">{formatObservationValue(cmp.latest.value, unit, cmp.latest.quality_flags, spec.code)}</p>
          <p className="kpi-delta">
            {cmp.previous ? (
              <>
                {isRateUnit(unit) ? formatValue(cmp.change, "percentage points") : formatChange(cmp.change, unit)}
                {cmp.pctChange !== null && ` (${formatSignedPercent(cmp.pctChange)})`}{" "}
                <span className="text-ink-2">
                  {cmp.basis}; was {formatObservationValue(cmp.previous.value, unit, cmp.previous.quality_flags, spec.code)}
                </span>
              </>
            ) : (
              <span className="text-ink-2">{cmp.basis}</span>
            )}
          </p>
          {spark ? (
            <Sparkline pts={spark} label={`${spec.label}: ${spark.length} observations`} />
          ) : (
            <p className="kpi-meta">Too few observations for a trend line.</p>
          )}
          <p className="kpi-meta">
            {cmp.latest.period_label} · {productName(seg!.product)} · {sourceName(def?.source ?? "")}
            {scope && ` · ${scope}`}
            <br />
            Released {formatDate(cmp.latest.available_from)}
            {cmp.latest.moe != null && ` · ${formatMoe(cmp.latest.moe, unit)} (90%)`}
          </p>
        </>
      ) : (
        <div className="py-1">
          <Availability code={spec.code} geo={g} />
        </div>
      )}
    </article>
  );
}
