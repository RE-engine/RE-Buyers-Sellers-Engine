"use client";

import { useId, useRef, type ReactNode } from "react";

/** ARIA tabs: Left/Right/Home/End move between tabs; the active tab is controlled by the caller (URL state). */
export function Tabs({ tabs, active, onChange, children }: { tabs: { id: string; label: string }[]; active: string; onChange: (id: string) => void; children: ReactNode }) {
  const id = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const idx = Math.max(0, tabs.findIndex((t) => t.id === active));
  const go = (i: number) => {
    const n = (i + tabs.length) % tabs.length;
    onChange(tabs[n].id);
    refs.current[n]?.focus();
  };
  return (
    <div>
      <div role="tablist" aria-label="Profile sections" className="flex flex-wrap gap-1 border-b border-line">
        {tabs.map((t, i) => (
          <button
            key={t.id}
            ref={(el) => {
              refs.current[i] = el;
            }}
            role="tab"
            id={`${id}-tab-${t.id}`}
            aria-selected={i === idx}
            aria-controls={`${id}-panel`}
            tabIndex={i === idx ? 0 : -1}
            className={`-mb-px border-b-2 px-3 py-1.5 text-sm ${i === idx ? "border-accent font-semibold text-accent" : "border-transparent text-ink-2 hover:text-ink"}`}
            onClick={() => onChange(t.id)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight") go(i + 1);
              else if (e.key === "ArrowLeft") go(i - 1);
              else if (e.key === "Home") go(0);
              else if (e.key === "End") go(tabs.length - 1);
            }}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-tab-${tabs[idx].id}`} className="pt-4" tabIndex={0}>
        {children}
      </div>
    </div>
  );
}
