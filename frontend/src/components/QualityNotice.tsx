import type { ReactNode } from "react";
import type { ExcludedUndatedRelease } from "@/types/api";

type Kind = "info" | "warning" | "error" | "experimental";

const STYLE: Record<Kind, { box: string; titleCls: string; label: string; icon: string }> = {
  info: { box: "border-line bg-surface", titleCls: "text-accent", label: "Note", icon: "ⓘ" },
  warning: { box: "border-warn/50 bg-warn-soft", titleCls: "text-warn", label: "Caution", icon: "⚠" },
  experimental: { box: "border-warn/60 bg-warn-soft", titleCls: "text-warn", label: "Experimental", icon: "⚗" },
  error: { box: "border-critical/60 bg-critical-soft", titleCls: "text-critical", label: "Error", icon: "✕" },
};

/** A notice whose meaning is carried by its label and icon as well as its color. */
export function Notice({ kind = "info", title, children }: { kind?: Kind; title?: string; children?: ReactNode }) {
  const s = STYLE[kind];
  return (
    <div role={kind === "error" ? "alert" : "note"} className={`rounded border px-3 py-2 text-xs leading-relaxed ${s.box}`}>
      <p className={`font-semibold ${s.titleCls}`}>
        <span aria-hidden="true" className="mr-1.5">
          {s.icon}
        </span>
        {s.label}
        {title ? `: ${title}` : ""}
      </p>
      {children ? <div className="mt-1 text-ink">{children}</div> : null}
    </div>
  );
}

/** API notes, excluded undated releases, and source attribution, always shown with the data they describe. */
export function QualityNotice({
  notes = [],
  attribution = [],
  snapshotId,
  excludedUndated,
}: {
  notes?: string[];
  attribution?: string[];
  snapshotId?: string;
  excludedUndated?: ExcludedUndatedRelease[] | null;
}) {
  if (!notes.length && !attribution.length && !snapshotId && !excludedUndated?.length) return null;
  return (
    <section aria-label="Data notes and sources" className="mt-3 rounded border border-line bg-surface-2 px-3 py-2 text-xs text-ink-2">
      {excludedUndated && excludedUndated.length > 0 && (
        <p className="mb-1.5 text-[11px] text-warn">
          <strong>Excluded by strict as-of cutoff (unknown availability date):</strong>{" "}
          {excludedUndated.map((u) => `${u.release_id} (${u.source_id}, ${u.observations.toLocaleString()} rows)`).join("; ")}.
        </p>
      )}
      {notes.length > 0 && (
        <ul className="list-disc space-y-0.5 pl-4">
          {notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      {attribution.length > 0 && (
        <p className="mt-1.5">
          <span className="font-semibold text-ink">Sources: </span>
          {attribution.join(" ")}
        </p>
      )}
      {snapshotId && (
        <p className="mt-1">
          <span className="font-semibold text-ink">Snapshot: </span>
          <code>{snapshotId}</code>
        </p>
      )}
    </section>
  );
}
