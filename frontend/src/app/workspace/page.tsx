"use client";

import Link from "next/link";
import { useState } from "react";
import { GeoSearch } from "@/components/GeoSearch";
import { Notice } from "@/components/QualityNotice";
import { formatDate, GEO_TYPE_LABEL } from "@/lib/format";
import { geoHrefForExtendedKey } from "@/lib/geoHierarchy";
import { geoKey, useSelection } from "@/lib/selection";
import { type ScreenGeoType, useWorkspace } from "@/lib/workspace";

export default function WorkspacePage() {
  const sel = useSelection();
  const ws = useWorkspace();
  const [importText, setImportText] = useState("");
  const [statusMsg, setStatusMsg] = useState<{ kind: "info" | "error"; text: string } | null>(null);
  const [noteGeo, setNoteGeo] = useState<string>(sel.geo ? geoKey(sel.geo) : ws.state.watchlist[0]?.geo ?? "");
  const [noteDraft, setNoteDraft] = useState<string>(ws.state.notes[noteGeo]?.text ?? "");

  const selectNoteGeo = (g: string) => {
    setNoteGeo(g);
    setNoteDraft(ws.state.notes[g]?.text ?? "");
  };

  const downloadWorkspace = () => {
    const json = JSON.stringify(ws.state, null, 2);
    const blob = new Blob([json], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `re-research-workspace-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Analyst Research Workspace</h1>
          <p className="text-xs text-ink-2">
            Local browser persistence for watchlists, recent markets, saved screens, comparisons, research notes, bookmarks, and preferences.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button type="button" className="btn-terminal" onClick={downloadWorkspace}>
            Export Workspace JSON
          </button>
          <button
            type="button"
            className="btn-terminal text-critical"
            onClick={() => {
              ws.clearWorkspace();
              setStatusMsg({ kind: "info", text: "Cleared local workspace configurations." });
            }}
          >
            Reset Local State
          </button>
        </div>
      </div>

      {statusMsg && (
        <Notice kind={statusMsg.kind} title={statusMsg.kind === "error" ? "Import error" : "Workspace updated"}>
          {statusMsg.text}
        </Notice>
      )}

      <Notice kind="info" title="Client-local persistence only">
        Configurations store only public geography identifiers (FIPS/CBSA), numeric thresholds, and your local analyst notes in browser <code>localStorage</code>. No credentials or confidential datasets are transmitted.
      </Notice>

      <div className="grid gap-4 lg:grid-cols-2">
        {/* Geographic Watchlist */}
        <section className="panel p-4 space-y-3" aria-label="Saved geographic watchlist">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
            <h2 className="panel-title">Geographic Watchlist ({ws.state.watchlist.length})</h2>
            <GeoSearch
              snapshot={sel.snapshot}
              label="Add market"
              onSelect={(h) => ws.toggleWatchlist(`${h.geo_type}:${h.geo_id}`, h.name ?? h.geo_id)}
            />
          </div>
          {ws.state.watchlist.length === 0 ? (
            <p className="text-xs text-ink-2">No markets starred yet. Click ★ on any market profile, map, or screener row.</p>
          ) : (
            <ul className="divide-y divide-line text-xs">
              {ws.state.watchlist.map((w) => (
                <li key={w.geo} className="flex items-center justify-between gap-2 py-2">
                  <div>
                    <Link className="font-semibold text-accent underline" href={sel.href(geoHrefForExtendedKey(w.geo))}>
                      {w.label}
                    </Link>
                    <span className="ml-2 font-mono text-[10px] text-ink-2">{w.geo}</span>
                    <span className="block text-[10px] text-ink-2">Added {formatDate(w.addedAt.slice(0, 10))}</span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <Link className="btn-terminal py-0.5" href={sel.href("/reports/", { geo: w.geo })}>
                      Report
                    </Link>
                    <button
                      type="button"
                      className="text-ink-2 hover:text-ink underline"
                      onClick={() => selectNoteGeo(w.geo)}
                    >
                      Note
                    </button>
                    <button
                      type="button"
                      className="text-critical underline"
                      onClick={() => ws.toggleWatchlist(w.geo, w.label)}
                    >
                      Remove
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {ws.state.watchlist.length >= 2 && (
            <Link
              href={sel.href("/compare/", { geos: ws.state.watchlist.slice(0, 5).map((w) => w.geo).join(",") })}
              className="btn-terminal inline-block border-accent bg-accent-soft font-semibold text-xs"
            >
              Compare Top {Math.min(5, ws.state.watchlist.length)} Watchlist Markets →
            </Link>
          )}
        </section>

        {/* Recent Markets & Bookmarks */}
        <section className="panel p-4 space-y-4" aria-label="Recent markets and bookmarks">
          <div>
            <h2 className="panel-title border-b border-line pb-2 mb-2">Recently Viewed Markets ({ws.state.recentMarkets.length})</h2>
            {ws.state.recentMarkets.length === 0 ? (
              <p className="text-xs text-ink-2">Markets you inspect will appear here automatically.</p>
            ) : (
              <div className="flex flex-wrap gap-1.5 text-xs">
                {ws.state.recentMarkets.map((r) => (
                  <Link key={r.geo} href={sel.href("/explore/", { geo: r.geo })} className="btn-terminal py-1">
                    {r.label}
                  </Link>
                ))}
              </div>
            )}
          </div>

          <div>
            <div className="flex items-center justify-between border-b border-line pb-2 mb-2">
              <h2 className="panel-title">Research Bookmarks ({ws.state.bookmarks.length})</h2>
              <button
                type="button"
                className="btn-terminal py-0.5 text-[11px]"
                onClick={() =>
                  ws.addBookmark(
                    `Workspace (${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })})`,
                    sel.href("/explore/"),
                  )
                }
              >
                + Bookmark Active View
              </button>
            </div>
            {ws.state.bookmarks.length === 0 ? (
              <p className="text-xs text-ink-2">Bookmark any filtered page view from the top bar or screener.</p>
            ) : (
              <ul className="space-y-1.5 text-xs">
                {ws.state.bookmarks.map((b) => (
                  <li key={b.id} className="flex items-center justify-between gap-2">
                    <Link href={b.href} className="text-accent underline truncate">
                      {b.title}
                    </Link>
                    <button type="button" className="text-ink-2 hover:text-critical" onClick={() => ws.removeBookmark(b.id)}>
                      Remove
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>

        {/* Saved Screener Configurations & Comparisons */}
        <section className="panel p-4 space-y-3" aria-label="Saved screens and comparisons">
          <h2 className="panel-title border-b border-line pb-2">Saved Screener Configs ({ws.state.savedScreens.length})</h2>
          {ws.state.savedScreens.length === 0 ? (
            <p className="text-xs text-ink-2">
              No saved screens yet. Configure rules in the <Link href={sel.href("/screener/")} className="text-accent underline">Market Screener</Link>.
            </p>
          ) : (
            <ul className="space-y-1.5 text-xs">
              {ws.state.savedScreens.map((s) => (
                <li key={s.id} className="flex items-center justify-between gap-2 border-b border-line/50 pb-1">
                  <div>
                    <Link
                      href={sel.href("/screener/", { cfg: JSON.stringify(s.config) })}
                      className="font-semibold text-accent underline"
                    >
                      {s.label}
                    </Link>
                    <span className="ml-2 text-[10px] text-ink-2">
                      {GEO_TYPE_LABEL[s.config.geoType]} · {s.config.rules.length} rules
                    </span>
                  </div>
                  <button type="button" className="text-critical underline" onClick={() => ws.deleteScreen(s.id)}>
                    Delete
                  </button>
                </li>
              ))}
            </ul>
          )}

          <h2 className="panel-title border-b border-line pb-2 pt-2">Saved Market Comparisons ({ws.state.savedComparisons.length})</h2>
          {ws.state.savedComparisons.length === 0 ? (
            <p className="text-xs text-ink-2">
              No saved comparisons yet. Save sets on <Link href={sel.href("/compare/")} className="text-accent underline">Compare Markets</Link>.
            </p>
          ) : (
            <ul className="space-y-1.5 text-xs">
              {ws.state.savedComparisons.map((c) => (
                <li key={c.id} className="flex items-center justify-between gap-2 border-b border-line/50 pb-1">
                  <Link
                    href={sel.href("/compare/", { geos: c.geos.join(","), metric: c.metric })}
                    className="font-semibold text-accent underline"
                  >
                    {c.label} ({c.geos.length} areas)
                  </Link>
                  <button type="button" className="text-critical underline" onClick={() => ws.deleteComparison(c.id)}>
                    Delete
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* Local Analyst Research Notes */}
        <section className="panel p-4 space-y-3" aria-label="Local research notes">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
            <h2 className="panel-title">Local Market Notes ({Object.keys(ws.state.notes).length})</h2>
            <GeoSearch
              snapshot={sel.snapshot}
              label="Select geography"
              onSelect={(h) => selectNoteGeo(`${h.geo_type}:${h.geo_id}`)}
            />
          </div>
          {noteGeo ? (
            <div className="space-y-2 text-xs">
              <p className="text-ink-2">
                Editing note for <code>{noteGeo}</code>
              </p>
              <textarea
                rows={4}
                maxLength={4000}
                className="control-input w-full font-sans"
                placeholder="Write local analyst observations, underwriting questions, or data caveats…"
                value={noteDraft}
                onChange={(e) => setNoteDraft(e.target.value)}
              />
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  className="btn-terminal border-accent bg-accent-soft font-semibold"
                  onClick={() => {
                    ws.setNote(noteGeo, noteDraft);
                    setStatusMsg({ kind: "info", text: `Saved note for ${noteGeo}.` });
                  }}
                >
                  Save Note
                </button>
                {ws.state.notes[noteGeo] && (
                  <button
                    type="button"
                    className="btn-terminal text-critical"
                    onClick={() => {
                      ws.setNote(noteGeo, "");
                      setNoteDraft("");
                    }}
                  >
                    Delete Note
                  </button>
                )}
              </div>
            </div>
          ) : (
            <p className="text-xs text-ink-2">Select a geography above or star a market to attach research notes.</p>
          )}
          {Object.keys(ws.state.notes).length > 0 && (
            <ul className="space-y-1 border-t border-line pt-2 text-xs">
              {Object.entries(ws.state.notes).map(([g, n]) => (
                <li key={g} className="flex items-center justify-between gap-2">
                  <button type="button" className="text-accent underline font-mono" onClick={() => selectNoteGeo(g)}>
                    {g}
                  </button>
                  <span className="truncate text-ink-2">{n.text}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {/* Persistent User Preferences + Import/Export */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="panel p-4 space-y-3 text-xs" aria-label="Workspace preferences">
          <h2 className="panel-title border-b border-line pb-2">Research Preferences</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1 font-semibold text-ink-2">
              Default Screener Level
              <select
                className="control-input"
                value={ws.state.preferences.defaultGeoType}
                onChange={(e) => ws.updatePreferences({ defaultGeoType: e.target.value as ScreenGeoType })}
              >
                <option value="metro">Metro area</option>
                <option value="county">County</option>
                <option value="state">State</option>
              </select>
            </label>
            <label className="flex flex-col gap-1 font-semibold text-ink-2">
              Default Min Population Floor
              <input
                type="number"
                min="0"
                step="5000"
                className="control-input tabular"
                value={ws.state.preferences.defaultMinPop}
                onChange={(e) => ws.updatePreferences({ defaultMinPop: Math.max(0, Number(e.target.value) || 0) })}
              />
            </label>
          </div>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={ws.state.preferences.excludeUnreliableByDefault}
              onChange={(e) => ws.updatePreferences({ excludeUnreliableByDefault: e.target.checked })}
            />
            Exclude unreliable (CV &gt; 30%) by default in new screens
          </label>
        </section>

        <section className="panel p-4 space-y-2 text-xs" aria-label="Import workspace configuration">
          <h2 className="panel-title border-b border-line pb-2">Import Workspace JSON</h2>
          <textarea
            rows={4}
            className="control-input w-full font-mono text-[11px]"
            placeholder='Paste exported JSON (`{"version": 1, "watchlist": ...}`)…'
            value={importText}
            onChange={(e) => setImportText(e.target.value)}
          />
          <button
            type="button"
            className="btn-terminal border-accent bg-accent-soft font-semibold"
            disabled={!importText.trim()}
            onClick={() => {
              const res = ws.importWorkspace(importText);
              if (res.ok) {
                setStatusMsg({ kind: "info", text: "Workspace JSON validated and imported." });
                setImportText("");
              } else {
                setStatusMsg({ kind: "error", text: res.error });
              }
            }}
          >
            Validate &amp; Import JSON
          </button>
        </section>
      </div>
    </div>
  );
}
