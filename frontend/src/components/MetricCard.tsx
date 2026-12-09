import { flagText, formatDate, formatMoe, formatObservationValue, missingReasonText, productName, RELIABILITY_TEXT, reliabilityOf, sourceName } from "@/lib/format";
import type { Observation } from "@/types/api";
import { EvidenceBadge } from "./Intel";

export function ReliabilityBadge({ grade }: { grade: string | null }) {
  if (!grade) return null;
  const cls =
    grade === "reliable"
      ? "border-good/50 bg-good-soft text-good"
      : grade === "use_caution"
        ? "border-warn/50 bg-warn-soft text-warn"
        : "border-critical/50 bg-critical-soft text-critical";
  const icon = grade === "reliable" ? "●" : grade === "use_caution" ? "◐" : "○";
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] font-medium ${cls}`} title={RELIABILITY_TEXT[grade]}>
      <span aria-hidden="true">{icon}</span>
      {RELIABILITY_TEXT[grade] ?? grade}
    </span>
  );
}

/** One metric value with its uncertainty, period, product, source and quality caveats. Null is never shown as 0. */
export function MetricCard({ obs, name, caveat }: { obs: Observation; name: string; caveat?: string | null }) {
  const missing = obs.value === null;
  const moe = formatMoe(obs.moe, obs.unit);
  const flags = obs.quality_flags.map(flagText).filter((f): f is string => !!f);
  return (
    <article className="flex flex-col justify-between border-t border-ink bg-surface px-0.5 pt-3 pb-2" aria-label={name}>
      <div>
        <div className="flex items-start justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-2">{name}</h3>
          <EvidenceBadge code={obs.metric_code} />
        </div>
        <p className={`mt-1.5 text-2xl font-semibold tabular tracking-tight ${missing ? "text-na" : "text-ink"}`} data-testid="metric-value">
          {formatObservationValue(obs.value, obs.unit, obs.quality_flags, obs.metric_code)}
        </p>
        {missing ? (
          <p className="mt-0.5 text-xs text-ink-2">{missingReasonText(obs.missing_reason)}</p>
        ) : (
          moe && <p className="mt-0.5 text-xs text-ink-2 tabular">{moe} (90% MOE)</p>
        )}
      </div>
      <div className="mt-2.5 border-t border-line pt-2">
        <p className="text-[11px] text-ink-2">
          {productName(obs.product)} · {obs.period_label} · {sourceName(obs.source_id)}
        </p>
        <p className="text-[11px] text-ink-2" title={obs.availability_basis ? `Availability basis: ${obs.availability_basis}` : undefined}>
          Available from{" "}
          {obs.available_from ? (
            <>
              {formatDate(obs.available_from)}
              {obs.availability_basis && obs.availability_basis !== "publication_date" && (
                <span className="ml-1 text-[10px] text-ink-2">({obs.availability_basis.replaceAll("_", " ")})</span>
              )}
            </>
          ) : (
            <span title="No verified publication date recorded; excluded when an as-of date filter is active.">
              Unknown (excluded by strict as-of cutoff)
            </span>
          )}
        </p>
        <div className="mt-1.5 flex flex-wrap gap-1">
          <ReliabilityBadge grade={reliabilityOf(obs.quality_flags, obs.value, obs.moe)} />
          {flags.map((f) => (
            <span key={f} className="rounded border border-line bg-surface-2 px-1.5 py-0.5 text-[10px] text-ink-2">
              {f}
            </span>
          ))}
        </div>
        {caveat && <p className="mt-1.5 text-[11px] italic text-ink-2">{caveat}</p>}
      </div>
    </article>
  );
}
