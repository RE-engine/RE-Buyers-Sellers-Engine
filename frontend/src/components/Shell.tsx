"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { apiUrl, useApi } from "@/services/api";
import { geoKey, useSelection } from "@/lib/selection";
import { formatDate, GEO_TYPE_LABEL } from "@/lib/format";
import { useWorkspace, WorkspaceProvider } from "@/lib/workspace";
import { MetricsProvider } from "./Async";
import { GeoSearch } from "./GeoSearch";
import type { Envelope, GeographyDetail, Health } from "@/types/api";

type NavLink = readonly [href: string, label: string, tag?: string];

/** Every link opens a working route; "#" anchors jump to a section of that page. Tags flag gated or research-only pages. */
export const NAV_GROUPS: readonly { title: string; links: readonly NavLink[] }[] = [
  {
    title: "Market Intelligence",
    links: [
      ["/", "National overview"],
      ["/explore/?tab=buyers", "Buyer intelligence"],
      ["/explore/?tab=homeowners", "Seller intelligence"],
      ["/explore/?tab=housing", "Market liquidity & supply"],
      ["/scenarios/", "Affordability"],
      ["/rentals/", "Rental intelligence"],
      ["/listings/", "Inventory & listings", "Gated"],
    ],
  },
  {
    title: "Property & Geographic",
    links: [
      ["/explore/", "Market profile (state · metro · county)"],
      ["/transactions/", "Recorded transactions"],
      ["/parcels/", "Parcel research", "Gated"],
      ["/zcta/", "ZIP / ZCTA intelligence"],
      ["/tracts/", "Census tracts"],
      ["/school-districts/", "School district intelligence"],
      ["/map/", "Spatial heatmaps"],
    ],
  },
  {
    title: "Research & Models",
    links: [
      ["/history/", "Historical analysis"],
      ["/compare/", "Market comparisons"],
      ["/screener/", "Market screening"],
      ["/rankings/", "Rankings"],
      ["/forecasts/", "Predictive models", "Experimental"],
      ["/forecasts/#backtesting", "Backtesting"],
      ["/scenarios/?calc=drivers", "Scenario analysis"],
      ["/indices/", "Experimental indices", "Experimental"],
      ["/segments/", "Market segments"],
      ["/expansion/", "Corporate expansion", "R&D"],
    ],
  },
  {
    title: "Governance & Data",
    links: [
      ["/coverage/", "Data coverage"],
      ["/data/#sources", "Source registry"],
      ["/data/#methodology", "Methodology & licensing"],
      ["/data/#metrics", "Metric definitions"],
      ["/forecasts/#model-documentation", "Model documentation"],
      ["/data/#quality", "Data quality"],
      ["/data/#snapshots", "Snapshot history"],
      ["/workspace/", "Watchlist & workspace"],
      ["/reports/", "Report builder"],
    ],
  },
];

/** Path part of a nav href ("/explore/?tab=buyers" -> "/explore/"). */
const navPath = (href: string) => href.split(/[?#]/)[0];
/** sel.href with the link's own query and hash carried over. */
function navHref(sel: ReturnType<typeof useSelection>, href: string): string {
  const [pathAndQuery, hash] = href.split("#");
  const [path, query] = pathAndQuery.split("?");
  const extra = Object.fromEntries(new URLSearchParams(query ?? ""));
  return sel.href(`${path}${hash ? `#${hash}` : ""}`, extra);
}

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
  // The current link is the one on this path whose own query matches the URL most specifically ("?tab=buyers" beats "/explore/").
  const currentHref = NAV_GROUPS.flatMap((g) => g.links)
    .map(([h]) => h)
    .filter((h) => !h.includes("#") && navPath(h) === norm(path))
    .map((h) => [h, [...new URLSearchParams(h.split("?")[1] ?? "")]] as const)
    .filter(([, q]) => q.every(([k, v]) => sel.get(k) === v))
    .sort((a, b) => b[1].length - a[1].length)[0]?.[0];
  const isCurrent = (href: string) => href === currentHref;
  const activeGroup = NAV_GROUPS.find((g) => g.links.some(([h]) => isCurrent(h)))?.title;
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
  const ctxGeo = sel.geo ?? { type: "nation" as const, id: "1" };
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
                          {links.map(([href, label, tag]) => (
                            <li key={href}>
                              <Link
                                href={navHref(sel, href)}
                                aria-current={isCurrent(href) ? "page" : undefined}
                                onClick={() => {
                                  setOpenGroup(null);
                                  setMenuOpen(false);
                                }}
                              >
                                <span>{label}</span>
                                {tag && <span className="nav-tag">{tag}</span>}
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
                    {sel.geo ? `${geoName ?? sel.geo.id} (${GEO_TYPE_LABEL[sel.geo.type]})` : "United States (Nation)"}
                  </strong>
                  {!sel.geo && <span className="text-[11px] text-ink-2">national default</span>}
                  {sel.geo && activeGeoKey && (
                    <>
                      <button
                        type="button"
                        className="ctx-action"
                        aria-pressed={ws.isWatched(activeGeoKey)}
                        onClick={() => ws.toggleWatchlist(activeGeoKey, geoName ?? sel.geo!.id)}
                        title={ws.isWatched(activeGeoKey) ? "Remove from watchlist" : "Add to watchlist"}
                      >
                        <span aria-hidden="true">{ws.isWatched(activeGeoKey) ? "★" : "☆"}</span>{" "}
                        {ws.isWatched(activeGeoKey) ? "Watched" : "Watch"}
                      </button>
                      <button type="button" className="ctx-action" onClick={() => sel.update({ geo: null })} title="Return to the national market">
                        Reset to U.S.
                      </button>
                    </>
                  )}
                </span>

                <span className="flex items-center gap-1.5" data-testid="data-dates-summary">
                  <span className="status-mark" data-state={health.error ? "error" : statusOk ? "ok" : "warn"} aria-hidden="true" />
                  <span>
                    {health.error ? (
                      <strong className="text-critical">API not reachable</strong>
                    ) : health.data && !statusOk ? (
                      <strong className="text-critical">Data status: {health.data.data_status}</strong>
                    ) : (
                      <>
                        Snapshot built <strong className="text-ink tabular">{formatDate(health.data?.snapshot_built_at ?? null)}</strong>
                        <span className="mx-1 text-line" aria-hidden="true">|</span>
                        Latest source release <strong className="text-ink tabular">{formatDate(health.data?.latest_release_available ?? null)}</strong>
                      </>
                    )}
                  </span>
                </span>

                <label className="flex items-center gap-1.5">
                  <span>Point-in-time cutoff</span>
                  <input
                    type="date"
                    className="control-input py-0.5 text-xs tabular"
                    value={sel.asOf ?? ""}
                    max={new Date().toISOString().slice(0, 10)}
                    onChange={(e) => sel.update({ as_of: e.target.value || null })}
                    aria-describedby="asof-help"
                  />
                  {sel.asOf ? (
                    <button type="button" className="ctx-action" onClick={() => sel.update({ as_of: null })}>
                      Use latest
                    </button>
                  ) : (
                    <span className="text-[11px] text-ink-2">none (latest data)</span>
                  )}
                </label>
                <span id="asof-help" className="sr-only">
                  Limits every view to releases published on or before this date. Releases with unknown publication dates are excluded.
                </span>

                <details className="provenance">
                  <summary>Provenance</summary>
                  <div className="prov-pop">
                  <dl>
                    <dt>Snapshot ID</dt>
                    <dd><code>{activeSnap ?? "…"}</code>{sel.snapshot ? " (pinned)" : " (current)"}</dd>
                    <dt>Releases</dt>
                    <dd className="tabular">{health.data?.releases?.toLocaleString() ?? "…"}</dd>
                    <dt>Last retrieval</dt>
                    <dd className="tabular">{formatDate(health.data?.latest_retrieved_at ?? null)}</dd>
                    <dt>Checked</dt>
                    <dd className="tabular">{formatDate(health.data?.checked_at ?? null)}</dd>
                  </dl>
                  <p>Each dataset keeps its own release date; see <Link href={sel.href("/data/#sources")}>source releases</Link>.</p>
                  </div>
                </details>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Link href={sel.href("/explore/", { geo: geoKey(ctxGeo) })} className="btn-terminal">
                  Profile
                </Link>
                <Link href={sel.href("/compare/", { geos: geoKey(ctxGeo) })} className="btn-terminal">
                  Compare
                </Link>
                <details className="menu-disclosure">
                  <summary className="btn-terminal">Export</summary>
                  <ul>
                    <li>
                      <a href={apiUrl(`/reports/market/${ctxGeo.type}/${ctxGeo.id}`, sel.apiParams)} target="_blank" rel="noopener">
                        Printable market profile (HTML)
                      </a>
                    </li>
                    <li>
                      <a href={apiUrl("/export.csv", { geo_type: ctxGeo.type, geo_id: ctxGeo.id, ...sel.apiParams, limit: 100000 })} download>
                        Observations with provenance (CSV)
                      </a>
                    </li>
                    <li>
                      <a href={apiUrl(`/geographies/${ctxGeo.type}/${ctxGeo.id}/profile`, sel.apiParams)} target="_blank" rel="noopener">
                        Structured profile (JSON)
                      </a>
                    </li>
                    <li>
                      <Link href={sel.href("/reports/")}>Report builder</Link>
                    </li>
                  </ul>
                </details>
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
                  {NAV_GROUPS.flatMap((g) => g.links).map(([href, label]) => (
                    <Link
                      key={href}
                      href={navHref(sel, href)}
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
