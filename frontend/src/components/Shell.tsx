"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { apiUrl, useApi } from "@/services/api";
import { useSelection } from "@/lib/selection";
import { GEO_TYPE_LABEL } from "@/lib/format";
import { MetricsProvider } from "./Async";
import type { Envelope, GeographyDetail, Health } from "@/types/api";

const NAV = [
  ["/", "Overview"],
  ["/explore/", "Market profile"],
  ["/map/", "Map"],
  ["/compare/", "Compare"],
  ["/rankings/", "Rankings"],
  ["/segments/", "Segments"],
  ["/forecasts/", "Forecasts"],
  ["/scenarios/", "Scenarios"],
  ["/expansion/", "Expansion (Research)"],
  ["/school-districts/", "School districts"],
  ["/data/", "Data & methods"],
] as const;

export function Shell({ children }: { children: ReactNode }) {
  const sel = useSelection();
  const path = usePathname();
  const health = useApi<Health>(apiUrl("/health"));
  const geo = useApi<Envelope<GeographyDetail>>(
    sel.geo ? apiUrl(`/geographies/${sel.geo.type}/${sel.geo.id}`, { snapshot_id: sel.snapshot }) : null,
  );
  const geoName = geo.data?.data.vintages[0]?.name;
  const norm = (p: string) => (p.endsWith("/") ? p : `${p}/`);

  return (
    <MetricsProvider snapshot={sel.snapshot}>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-surface focus:p-2">
        Skip to content
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2">
          <Link href={sel.href("/")} className="text-sm font-bold tracking-tight">
            RE Demographic Intelligence
          </Link>
          <nav aria-label="Main">
            <ul className="flex flex-wrap gap-1 text-sm">
              {NAV.map(([href, label]) => {
                const current = norm(path) === href;
                return (
                  <li key={href}>
                    <Link
                      href={sel.href(href)}
                      aria-current={current ? "page" : undefined}
                      className={`rounded px-2 py-1 ${current ? "bg-accent-soft font-semibold text-accent" : "text-ink-2 hover:text-ink"}`}
                    >
                      {label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
        </div>
        <div className="border-t border-line bg-page">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-1 px-4 py-1.5 text-xs text-ink-2">
            <span>
              Market:{" "}
              <strong className="text-ink" data-testid="selected-market">
                {sel.geo ? `${geoName ?? sel.geo.id} (${GEO_TYPE_LABEL[sel.geo.type]})` : "none selected"}
              </strong>
            </span>
            <label className="flex items-center gap-1">
              Data available as of
              <input
                type="date"
                className="rounded border border-axis bg-surface px-1 py-0.5 text-xs text-ink"
                value={sel.asOf ?? ""}
                max={new Date().toISOString().slice(0, 10)}
                onChange={(e) => sel.update({ as_of: e.target.value || null })}
                aria-describedby="asof-help"
              />
              {sel.asOf && (
                <button type="button" className="underline" onClick={() => sel.update({ as_of: null })}>
                  latest
                </button>
              )}
            </label>
            <span id="asof-help" className="sr-only">
              Limits every view to releases published on or before this date. Releases with unknown publication dates are excluded.
            </span>
            <span>
              Snapshot: <code className="text-ink">{sel.snapshot ?? health.data?.current_snapshot ?? "…"}</code>
              {health.data && health.data.data_status !== "ready" && (
                <strong className="ml-2 text-critical">Data status: {health.data.data_status}</strong>
              )}
              {health.error && <strong className="ml-2 text-critical">API not reachable</strong>}
            </span>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-7xl px-4 py-5">
        {children}
      </main>
      <footer className="mx-auto max-w-7xl px-4 pb-8 text-xs text-ink-2">
        Aggregate public statistics for research. Not for targeting individual sellers, lending eligibility, underwriting or appraisal.
        Forecasts are experimental and not approved for decisions.
      </footer>
    </MetricsProvider>
  );
}
