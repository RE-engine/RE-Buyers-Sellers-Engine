import type { ReactNode } from "react";

type Kind = "info" | "warning" | "error" | "experimental";

const STYLE: Record<Kind, { box: string; label: string; icon: string }> = {
  info: { box: "border-line bg-surface", label: "Note", icon: "ⓘ" },
  warning: { box: "border-[#e8c46a] bg-warn-soft", label: "Caution", icon: "⚠" },
  experimental: { box: "border-[#e8c46a] bg-warn-soft", label: "Experimental", icon: "⚗" },
  error: { box: "border-[#e3a3a3] bg-critical-soft", label: "Error", icon: "✕" },
};

/** A notice whose meaning is carried by its label and icon as well as its color. */
export function Notice({ kind = "info", title, children }: { kind?: Kind; title?: string; children?: ReactNode }) {
  const s = STYLE[kind];
  return (
    <div role={kind === "error" ? "alert" : "note"} className={`rounded-md border px-3 py-2 text-sm ${s.box}`}>
      <p className="font-semibold">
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

/** API notes and source attribution, always shown with the data they describe. */
export function QualityNotice({ notes = [], attribution = [], snapshotId }: { notes?: string[]; attribution?: string[]; snapshotId?: string }) {
  if (!notes.length && !attribution.length && !snapshotId) return null;
  return (
    <section aria-label="Data notes and sources" className="mt-4 rounded-md border border-line bg-surface px-3 py-2 text-xs text-ink-2">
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
