import { formatMoe, formatValue, missingReasonText, productName } from "@/lib/format";
import type { Observation } from "@/types/api";

/** Sort key for bin labels such as "Less than $10,000", "$10,000 to $14,999", "25-34", ">74", "Moved in 2021 or later". */
export function binOrder(label: string): number {
  const l = label.replace(/^Total!!/, "");
  if (/^(less than|under|<)/i.test(l)) return -1;
  const m = /(\d[\d,]*)/.exec(l);
  if (!m) return Number.MAX_SAFE_INTEGER;
  const n = Number(m[1].replaceAll(",", ""));
  return /^>/.test(l) ? n + 0.5 : n;
}

export const binLabel = (c: string) => c.replace(/^Total!!/, "").replaceAll("!!", " · ");

/** A distribution across categories as a table with inline bars: labels and numbers are text, not color. */
export function Distribution({ rows, title, note }: { rows: Observation[]; title: string; note?: string }) {
  const sorted = [...rows].sort((a, b) => binOrder(a.category) - binOrder(b.category) || a.category.localeCompare(b.category));
  const total = sorted.reduce((s, r) => s + (r.value ?? 0), 0);
  const allPublished = sorted.every((r) => r.value !== null);
  const max = Math.max(...sorted.map((r) => r.value ?? 0), 1);
  const head = sorted[0];
  const modal = allPublished && sorted.length ? sorted.reduce((a, b) => ((b.value ?? 0) > (a.value ?? 0) ? b : a), sorted[0]) : null;
  return (
    <section className="panel overflow-hidden" aria-label={title}>
      <div className="panel-header">
        <div>
          <h3 className="panel-title">{title}</h3>
          {head && (
            <p className="text-[11px] text-ink-2">
              {productName(head.product)} · {head.period_label} · {head.unit}
              {modal && total > 0 && ` · Modal bracket: ${binLabel(modal.category)} (${((100 * (modal.value ?? 0)) / total).toFixed(1)}%)`}
            </p>
          )}
        </div>
        {allPublished && total > 0 && (
          <span className="text-xs font-medium text-ink-2 tabular">Total: {formatValue(total, head?.unit)}</span>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="data">
          <thead>
            <tr>
              <th scope="col">Category</th>
              <th scope="col" className="num">
                Count
              </th>
              <th scope="col" className="num">
                Share
              </th>
              <th scope="col" className="w-1/3">
                <span className="sr-only">Bar</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={r.category}>
                <th scope="row" className="!font-normal !normal-case !tracking-normal !text-ink">
                  {binLabel(r.category)}
                </th>
                <td className="num">
                  {r.value === null ? <span title={missingReasonText(r.missing_reason)}>Unavailable</span> : formatValue(r.value, r.unit)}
                  {r.moe !== null && <span className="block text-[11px] text-ink-2">{formatMoe(r.moe, r.unit)}</span>}
                </td>
                <td className="num">{r.value !== null && allPublished && total > 0 ? `${((100 * r.value) / total).toFixed(1)}%` : "—"}</td>
                <td aria-hidden="true">
                  <div className="h-2 rounded-xs bg-series-1/85" style={{ width: `${((r.value ?? 0) / max) * 100}%` }} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {note && <p className="border-t border-line px-3 py-2 text-[11px] italic text-ink-2">{note}</p>}
    </section>
  );
}
