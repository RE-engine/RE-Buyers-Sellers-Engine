"use client";

import { useId, useMemo, useState } from "react";
import type { Feature, Geometry } from "geojson";
import { apiUrl, useApi } from "@/services/api";
import type { Boundaries } from "@/maps/MarketMap";
import type { ExpansionEventItem } from "@/types/intelligence";

const W = 680;
const H = 380;
// Bounding box for contiguous 48 states + DC
const LON_MIN = -125;
const LON_MAX = -66;
const LAT_MIN = 24;
const LAT_MAX = 50;

function project(lon: number, lat: number): [number, number] {
  const x = ((lon - LON_MIN) / (LON_MAX - LON_MIN)) * (W - 24) + 12;
  const y = (1 - (lat - LAT_MIN) / (LAT_MAX - LAT_MIN)) * (H - 24) + 12;
  return [x, y];
}

function ringToPath(ring: number[][]): string {
  return ring
    .map((pt, i) => {
      const [x, y] = project(pt[0], pt[1]);
      return `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ") + " Z";
}

function featurePath(f: Feature<Geometry>): string {
  const g = f.geometry;
  if (!g) return "";
  if (g.type === "Polygon") {
    return g.coordinates.map(ringToPath).join(" ");
  }
  if (g.type === "MultiPolygon") {
    return g.coordinates.map((poly) => poly.map(ringToPath).join(" ")).join(" ");
  }
  return "";
}

export function ExpansionGeoMap({
  events,
  selectedState,
  onSelectState,
  snapshot,
}: {
  events: ExpansionEventItem[];
  selectedState: string | null;
  onSelectState: (fips: string | null) => void;
  snapshot: string | null;
}) {
  const id = useId();
  const [showTable, setShowTable] = useState(false);
  const bounds = useApi<Boundaries>(apiUrl("/boundaries/state", { snapshot_id: snapshot }));

  const stateStats = useMemo(() => {
    const map = new Map<string, { count: number; jobs: number; capex: number; verified: number }>();
    for (const ev of events) {
      if (!ev.state) continue;
      const cur = map.get(ev.state) ?? { count: 0, jobs: 0, capex: 0, verified: 0 };
      cur.count += 1;
      cur.jobs += ev.jobs_announced ?? 0;
      cur.capex += ev.investment_usd ?? 0;
      if (ev.verification_status === "primary_verified" || ev.verification_status === "secondary_verified") cur.verified += 1;
      map.set(ev.state, cur);
    }
    return map;
  }, [events]);

  const topMetros = useMemo(() => {
    const map = new Map<string, { title: string; count: number; jobs: number }>();
    for (const ev of events) {
      const k = ev.metro ?? ev.county ?? "unmapped";
      const title = ev.metro_title ?? (ev.municipality ? `${ev.municipality}, ${ev.state ?? ""}` : k);
      const cur = map.get(k) ?? { title, count: 0, jobs: 0 };
      cur.count += 1;
      cur.jobs += ev.jobs_announced ?? 0;
      map.set(k, cur);
    }
    return [...map.entries()].map(([k, v]) => ({ key: k, ...v })).sort((a, b) => b.count - a.count || b.jobs - a.jobs).slice(0, 8);
  }, [events]);

  const stateNames = useMemo(
    () => new Map((bounds.data?.features ?? []).map((f) => [f.properties.geo_id, f.properties.name])),
    [bounds.data],
  );

  const maxCount = Math.max(1, ...[...stateStats.values()].map((s) => s.count));
  const fillFor = (count: number) => {
    if (!count) return "#ffffff";
    const ratio = count / maxCount;
    if (ratio >= 0.7) return "#141414";
    if (ratio >= 0.4) return "#4a4a4a";
    if (ratio >= 0.18) return "#7a7a7a";
    return "#b4b4b4";
  };

  const stateRows = [...stateStats.entries()]
    .map(([fips, s]) => ({ fips, name: stateNames.get(fips) ?? `State ${fips}`, ...s }))
    .sort((a, b) => b.count - a.count || b.jobs - a.jobs);

  return (
    <section className="panel p-3 space-y-3" aria-label="Geographic event distribution">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
        <div>
          <h2 id={`${id}-title`} className="panel-title">
            Geographic Distribution of Corporate Announcements
          </h2>
          <p className="text-[11px] text-ink-2">
            Click a state to filter the event register below ({events.length} events in current scope). Contiguous U.S. display; full state counts in table view.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {selectedState && (
            <button type="button" className="btn-terminal text-accent" onClick={() => onSelectState(null)}>
              Clear state filter ({stateNames.get(selectedState) ?? selectedState})
            </button>
          )}
          <button type="button" className="text-xs text-accent underline" onClick={() => setShowTable((v) => !v)} aria-expanded={showTable}>
            {showTable ? "Show map" : "Show table"}
          </button>
        </div>
      </div>

      {showTable ? (
        <div tabIndex={0} aria-label="State corporate announcement counts" className="overflow-x-auto max-h-72">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">State</th>
                <th scope="col" className="num">Events</th>
                <th scope="col" className="num">Verified</th>
                <th scope="col" className="num">Announced jobs*</th>
              </tr>
            </thead>
            <tbody>
              {stateRows.map((r) => (
                <tr key={r.fips}>
                  <td>
                    <button type="button" className="text-left text-accent underline" onClick={() => onSelectState(selectedState === r.fips ? null : r.fips)}>
                      {r.name}
                    </button>
                  </td>
                  <td className="num">{r.count}</td>
                  <td className="num">{r.verified}</td>
                  <td className="num">{r.jobs.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1.4fr_1fr]">
          <div className="overflow-hidden rounded border border-line bg-page p-2">
            {bounds.data ? (
              <svg viewBox={`0 0 ${W} ${H}`} className="block w-full h-auto" role="group" aria-label="U.S. state map of corporate expansion announcements">
                {bounds.data.features
                  .filter((f) => !["02", "15", "72", "60", "66", "69", "78"].includes(f.properties.geo_id))
                  .map((f) => {
                    const fips = f.properties.geo_id;
                    const stat = stateStats.get(fips);
                    const count = stat?.count ?? 0;
                    const isSelected = selectedState === fips;
                    return (
                      <path
                        key={fips}
                        d={featurePath(f)}
                        fill={fillFor(count)}
                        stroke={isSelected ? "#0a0a0a" : "#bdbdbd"}
                        strokeWidth={isSelected ? 2.5 : 0.6}
                        className="cursor-pointer transition-opacity hover:opacity-85"
                        tabIndex={0}
                        role="button"
                        aria-label={`${f.properties.name}: ${count} events`}
                        aria-pressed={isSelected}
                        onClick={() => onSelectState(isSelected ? null : fips)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            onSelectState(isSelected ? null : fips);
                          }
                        }}
                      >
                        <title>
                          {f.properties.name}: {count} {count === 1 ? "event" : "events"}
                          {stat?.jobs ? ` (${stat.jobs.toLocaleString()} announced jobs*)` : ""}
                        </title>
                      </path>
                    );
                  })}
              </svg>
            ) : (
              <p className="p-4 text-xs text-ink-2">State boundaries unavailable in current view; switch to table view for state totals.</p>
            )}
          </div>

          <div className="space-y-2">
            <h3 className="text-[11px] font-bold uppercase tracking-wider text-ink-2">Top Target Markets in Register</h3>
            <ul className="space-y-1.5 text-xs">
              {topMetros.map((m) => (
                <li key={m.key} className="rounded border border-line bg-surface-2 px-2.5 py-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink truncate">{m.title}</span>
                    <span className="shrink-0 font-mono text-accent">{m.count} {m.count === 1 ? "event" : "events"}</span>
                  </div>
                  <div className="mt-1 h-1.5 w-full rounded bg-line">
                    <div className="h-full rounded bg-series-1" style={{ width: `${(100 * m.count) / Math.max(1, topMetros[0]?.count ?? 1)}%` }} />
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </section>
  );
}
