import { flagText, formatDate, formatMoe, formatValue, missingReasonText, productName, RELIABILITY_TEXT, reliabilityOf, sourceName } from "@/lib/format";
import type { Observation } from "@/types/api";

export function ReliabilityBadge({ grade }: { grade: string | null }) {
  if (!grade) return null;
  const cls =
    grade === "reliable" ? "border-[#9fd3a8] text-good" : grade === "use_caution" ? "border-[#e8c46a] text-warn" : "border-[#e3a3a3] text-critical";
  const icon = grade === "reliable" ? "●" : grade === "use_caution" ? "◐" : "○";
  return (
    <span className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] ${cls}`} title={RELIABILITY_TEXT[grade]}>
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
    <article className="flex flex-col rounded-lg border border-line bg-surface p-3" aria-label={name}>
      <h3 className="text-sm font-medium text-ink-2">{name}</h3>
      <p className={`mt-1 text-2xl font-semibold ${missing ? "text-na" : ""}`} data-testid="metric-value">
        {formatValue(obs.value, obs.unit)}
      </p>
      {missing ? (
        <p className="text-xs text-ink-2">{missingReasonText(obs.missing_reason)}</p>
      ) : (
        moe && <p className="text-xs text-ink-2">{moe} (90% margin of error)</p>
      )}
      <p className="mt-2 text-xs text-ink-2">
        {productName(obs.product)} · {obs.period_label} · {sourceName(obs.source_id)}
      </p>
      <p className="text-xs text-ink-2">Available from {formatDate(obs.available_from)}</p>
      <div className="mt-2 flex flex-wrap gap-1">
        <ReliabilityBadge grade={reliabilityOf(obs.quality_flags)} />
        {flags.map((f) => (
          <span key={f} className="rounded bg-page px-1.5 py-0.5 text-[11px] text-ink-2">
            {f}
          </span>
        ))}
      </div>
      {caveat && <p className="mt-2 text-xs italic text-ink-2">{caveat}</p>}
    </article>
  );
}
