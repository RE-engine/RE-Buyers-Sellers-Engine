"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { apiUrl, useApi } from "@/services/api";
import { geoKey, useSelection } from "@/lib/selection";
import { GEO_TYPE_LABEL } from "@/lib/format";
import { useWorkspace, WorkspaceProvider } from "@/lib/workspace";
import { MetricsProvider } from "./Async";
import { GeoSearch } from "./GeoSearch";
import type { Envelope, GeographyDetail, Health } from "@/types/api";

const NAV_GROUPS = [
  {
    title: "Market Intelligence",
    links: [
      ["/", "Overview"],
      ["/coverage/", "Coverage center"],
      ["/explore/", "Market profile"],
      ["/screener/", "Market screener"],
      ["/map/", "Geographic map"],
      ["/compare/", "Compare markets"],
      ["/history/", "Historical replay"],
      ["/rankings/", "Rankings"],
      ["/indices/", "Market indices"],
    ],
  },
  {
    title: "Property & Granular",
    links: [
      ["/zcta/", "ZCTA / ZIP lookup"],
      ["/tracts/", "Census tracts"],
      ["/transactions/", "Transactions"],
      ["/parcels/", "Parcel explorer"],
      ["/listings/", "Inventory & listings"],
      ["/rentals/", "Rental market"],
    ],
  },
  {
    title: "Research & Models",
    links: [
      ["/segments/", "Market segments"],
      ["/forecasts/", "Forecasts"],
      ["/scenarios/", "Mortgage scenarios"],
      ["/expansion/", "Corporate expansion"],
      ["/school-districts/", "School districts"],
    ],
  },
  {
    title: "Governance & Data",
    links: [
      ["/workspace/", "Research workspace"],
      ["/reports/", "Report builder"],
      ["/data/", "Data & ops"],
    ],
  },
] as const;

export function Shell({ children }: { children: ReactNode }) {
  return (
    <WorkspaceProvider>
      <ShellInner>{children}</ShellInner>
    </WorkspaceProvider>
  );
}

function ShellInner({ children }: { children: ReactNode }) {
  const sel = useSelection();
  const ws = useWorkspace();
  const [menuOpen, setMenuOpen] = useState(false);
  const [quickOpen, setQuickOpen] = useState(false);
  const [copiedCite, setCopiedCite] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const path = usePathname();
  const health = useApi<Health>(apiUrl("/health"));
  const geo = useApi<Envelope<GeographyDetail>>(
    sel.geo ? apiUrl(`/geographies/${sel.geo.type}/${sel.geo.id}`, { snapshot_id: sel.snapshot }) : null,
  );
  const geoName = geo.data?.data.vintages[0]?.name;
  const activeGeoKey = sel.geo ? geoKey(sel.geo) : null;
  useEffect(() => {
    if (activeGeoKey && geoName) {
      ws.recordRecent(activeGeoKey, geoName);
    }
  }, [activeGeoKey, geoName]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      const editing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target as HTMLElement | null)?.isContentEditable;
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (!editing && e.key === "/")) {
        e.preventDefault();
        setQuickOpen((v) => !v);
      } else if (e.key === "Escape" && quickOpen) {
        setQuickOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [quickOpen]);
  const norm = (p: string) => (p.endsWith("/") ? p : `${p}/`);
  const [openGroup, setOpenGroup] = useState<string | null>(null);
  const navRef = useRef<HTMLElement>(null);
  const activeGroup = NAV_GROUPS.find((g) => g.links.some(([h]) => h === norm(path)))?.title;
  useEffect(() => {
    setOpenGroup(null);
    setMenuOpen(false);
  }, [path]);
  useEffect(() => {
    if (!openGroup) return;
    const onDown = (e: MouseEvent) => {
      if (!navRef.current?.contains(e.target as Node)) setOpenGroup(null);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [openGroup]);
  /** Disclosure navigation: Arrow keys open a category and move through its links; Escape closes it and returns focus. */
  const onGroupKey = (e: ReactKeyboardEvent<HTMLLIElement>, title: string) => {
    const el = e.currentTarget;
    const trigger = el.querySelector<HTMLButtonElement>(".topnav-trigger");
    const links = () => [...el.querySelectorAll<HTMLAnchorElement>(".nav-drop a")];
    const i = links().indexOf(document.activeElement as HTMLAnchorElement);
    if (e.key === "Escape" && openGroup === title) {
      e.preventDefault();
      e.stopPropagation();
      setOpenGroup(null);
      trigger?.focus();
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (openGroup !== title) {
        setOpenGroup(title);
        requestAnimationFrame(() => links()[0]?.focus());
      } else links()[Math.min(i + 1, links().length - 1)]?.focus();
    } else if (e.key === "ArrowUp" && openGroup === title) {
      e.preventDefault();
      if (i <= 0) trigger?.focus();
      else links()[i - 1]?.focus();
    } else if ((e.key === "Home" || e.key === "End") && i >= 0) {
      e.preventDefault();
      const all = links();
      all[e.key === "Home" ? 0 : all.length - 1]?.focus();
    }
  };
  const activeSnap = sel.snapshot ?? health.data?.current_snapshot;
  const statusOk = health.data?.data_status === "ready";

  return (
    <MetricsProvider snapshot={sel.snapshot}>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-surface focus:p-2">
        Skip to content
      </a>
      <div className="app-shell">
        <header
          className="topnav no-print"
          onKeyDown={(event) => {
            if (menuOpen && !openGroup && event.key === "Escape") {
              setMenuOpen(false);
              menuButton.current?.focus();
            }
          }}
        >
          <div className="topnav-row">
            <Link href={sel.href("/")} className="brand">
              <span className="monogram" aria-hidden="true">RE</span>
              <span>
                RE Intelligence
                <span className="block text-[10px] font-medium uppercase tracking-wider text-ink-2">Institutional Engine</span>
              </span>
            </Link>
            <nav ref={navRef} id="workspace-nav" aria-label="Main" className={`topnav-nav ${menuOpen ? "nav-open" : ""}`}>
              <ul className="topnav-groups">
                {NAV_GROUPS.map(({ title, links }) => {
                  const id = `nav-${title.replace(/[^a-z]+/gi, "-").toLowerCase()}`;
                  const open = openGroup === title;
                  return (
                    <li
                      key={title}
                      className="topnav-group"
                      onKeyDown={(e) => onGroupKey(e, title)}
                      onBlur={(e) => {
                        if (open && !e.currentTarget.contains(e.relatedTarget as Node | null)) setOpenGroup(null);
                      }}
                    >
                      <button
                        type="button"
                        className="topnav-trigger"
                        aria-expanded={open}
                        aria-controls={id}
                        data-active={activeGroup === title ? "true" : undefined}
                        onClick={() => setOpenGroup(open ? null : title)}
                      >
                        {title}
                        <span aria-hidden="true" className="topnav-caret" />
                      </button>
                      {open && (
                        <ul id={id} className="nav-drop">
                          {links.map(([href, label]) => (
                            <li key={href}>
                              <Link
                                href={sel.href(href)}
                                aria-current={norm(path) === href ? "page" : undefined}
                                onClick={() => {
                                  setOpenGroup(null);
                                  setMenuOpen(false);
                                }}
                              >
                                <span>{label}</span>
                                {href === "/expansion/" && <span className="nav-tag">R&amp;D</span>}
                                {(href === "/listings/" || href === "/parcels/") && <span className="nav-tag">Gated</span>}
                              </Link>
                            </li>
                          ))}
                        </ul>
                      )}
                    </li>
                  );
                })}
              </ul>
            </nav>
            <div className="topnav-tools">
                  <button
                    type="button"
                    className="btn-terminal"
                    onClick={() => setQuickOpen(true)}
                    title="Global market search and route palette (Shortcut: / or Ctrl/Cmd+K)"
                  >
                    Search<span className="kbd-hint">markets (/)</span>
                  </button>
                  <button
                    type="button"
                    className="btn-terminal"
                    onClick={() => {
                      const cite = `RE Buyers & Sellers Intelligence Engine · Snapshot ${activeSnap ?? "current"} · As-of ${sel.asOf ?? "latest"}${activeGeoKey ? ` · ${geoName ?? activeGeoKey} (${activeGeoKey})` : ""} · Path ${norm(path)}`;
                      navigator.clipboard?.writeText(cite);
                      setCopiedCite(true);
                      setTimeout(() => setCopiedCite(false), 2000);
                    }}
                  >
                    {copiedCite ? "Copied" : "Copy Cite"}
                  </button>
                  <Link href={sel.href("/workspace/")} className="btn-terminal">
                    Watchlist ({ws.state.watchlist.length})
                  </Link>
              <button
                ref={menuButton}
                type="button"
                className="menu-toggle"
                aria-controls="workspace-nav"
                aria-expanded={menuOpen}
                onClick={() => {
                  setMenuOpen(!menuOpen);
                  setOpenGroup(menuOpen ? null : activeGroup ?? null);
                }}
              >
                {menuOpen ? "Close" : "Menu"}
              </button>
            </div>
          </div>
        </header>

          <div className="context-bar">
            <div className="mx-auto flex max-w-[110rem] flex-wrap items-center justify-between gap-x-5 gap-y-1.5 px-4 py-1.5 sm:px-6 text-xs text-ink-2">
              <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5">
                <span className="flex items-center gap-1.5">
                  <span className="uppercase tracking-wider text-[10px] font-semibold">Market</span>
                  <strong className="text-ink" data-testid="selected-market">
                    {sel.geo ? `${geoName ?? sel.geo.id} (${GEO_TYPE_LABEL[sel.geo.type]})` : "none selected"}
                  </strong>
                  {sel.geo && activeGeoKey && (
                    <>
                      <button
                        type="button"
                        className={ws.isWatched(activeGeoKey) ? "text-warn" : "text-ink-2 hover:text-ink"}
                        onClick={() => ws.toggleWatchlist(activeGeoKey, geoName ?? sel.geo!.id)}
                        title={ws.isWatched(activeGeoKey) ? "Remove from watchlist" : "Add to watchlist"}
                      >
                        <span aria-hidden="true">{ws.isWatched(activeGeoKey) ? "★" : "☆"}</span>{" "}
                        {ws.isWatched(activeGeoKey) ? "Watched" : "Watch"}
                      </button>
                      <button
                        type="button"
                        className="text-ink-2 underline hover:text-accent"
                        onClick={() => sel.update({ geo: null })}
                        title="Clear active geography"
                      >
                        clear
                      </button>
                    </>
                  )}
                </span>

                <label className="flex items-center gap-1.5">
                  <span>Data available as of</span>
                  <input
                    type="date"
                    className="rounded border border-axis bg-surface px-1.5 py-0.5 text-xs text-ink tabular"
                    value={sel.asOf ?? ""}
                    max={new Date().toISOString().slice(0, 10)}
                    onChange={(e) => sel.update({ as_of: e.target.value || null })}
                    aria-describedby="asof-help"
                  />
                  {sel.asOf && (
                    <button type="button" className="text-accent underline" onClick={() => sel.update({ as_of: null })}>
                      latest
                    </button>
                  )}
                </label>
                <span id="asof-help" className="sr-only">
                  Limits every view to releases published on or before this date. Releases with unknown publication dates are excluded.
                </span>

                <span className="flex items-center gap-1.5">
                  <span
                    className={`inline-block h-2 w-2 rounded-full ${health.error ? "bg-critical" : statusOk ? "bg-good" : "bg-warn"}`}
                    aria-hidden="true"
                  />
                  <span>Snapshot:</span>
                  <code className="text-ink">{activeSnap ?? "…"}</code>
                  {health.data && !statusOk && (
                    <strong className="ml-1 text-critical">Data status: {health.data.data_status}</strong>
                  )}
                  {health.error && <strong className="ml-1 text-critical">API not reachable</strong>}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {sel.geo && (
                  <>
                    <Link href={sel.href("/explore/")} className="btn-terminal">
                      Profile
                    </Link>
                    <Link href={sel.href("/compare/", { geos: geoKey(sel.geo) })} className="btn-terminal">
                      Compare
                    </Link>
                    <Link href={sel.href("/reports/")} className="btn-terminal">
                      Report Builder
                    </Link>
                    <a
                      href={apiUrl(`/reports/market/${sel.geo.type}/${sel.geo.id}`, sel.apiParams)}
                      target="_blank"
                      rel="noopener"
                      className="btn-terminal"
                    >
                      HTML Report
                    </a>
                    <a
                      href={apiUrl("/export.csv", { geo_type: sel.geo.type, geo_id: sel.geo.id, ...sel.apiParams, limit: 100000 })}
                      download
                      className="btn-terminal"
                    >
                      CSV
                    </a>
                  </>
                )}
              </div>
            </div>
          </div>

          <main id="main" className="mx-auto w-full max-w-[110rem] flex-1 px-4 py-5 sm:px-6">
            {children}
          </main>

          {quickOpen && (
            <div
              role="dialog"
              aria-modal="true"
              aria-label="Quick market jump and navigation"
              className="fixed inset-0 z-50 flex items-start justify-center bg-page/80 p-4 pt-16 no-print"
              onClick={() => setQuickOpen(false)}
            >
              <div className="panel w-full max-w-xl p-4 space-y-3 shadow-xl" onClick={(e) => e.stopPropagation()}>
                <div className="flex items-center justify-between border-b border-line pb-2">
                  <span className="panel-title">Global Market Search &amp; Navigation</span>
                  <button type="button" className="btn-terminal py-0.5 text-xs" onClick={() => setQuickOpen(false)}>
                    Esc
                  </button>
                </div>
                <GeoSearch
                  snapshot={sel.snapshot}
                  label="Select active geography"
                  onSelect={(h) => {
                    sel.update({ geo: `${h.geo_type}:${h.geo_id}` });
                    setQuickOpen(false);
                  }}
                />
                <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3 text-xs pt-1">
                  {NAV_GROUPS.flatMap((g): readonly (readonly [string, string])[] => g.links).map(([href, label]) => (
                    <Link
                      key={href}
                      href={sel.href(href)}
                      className="btn-terminal justify-between"
                      onClick={() => setQuickOpen(false)}
                    >
                      <span>{label}</span>
                      <span className="text-[10px] text-ink-2">→</span>
                    </Link>
                  ))}
                </div>
              </div>
            </div>
          )}

          <footer className="mx-auto w-full max-w-[110rem] border-t border-line px-4 py-4 sm:px-6 text-xs text-ink-2">
            Aggregate public statistics for institutional market research. Not for targeting individual sellers, lending eligibility, underwriting, or property appraisal.
            Forecasts are experimental and not approved for decisions.
          </footer>
      </div>
    </MetricsProvider>
  );
}
