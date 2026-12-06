"use client";

import { useEffect, useId, useRef, useState } from "react";
import { apiUrl, getJson } from "@/services/api";
import { GEO_TYPE_LABEL } from "@/lib/format";
import type { Envelope, GeoType, GeographyHit } from "@/types/api";

/** Accessible combobox (ARIA 1.2 pattern) over /geographies. Arrow keys move, Enter selects, Escape closes. */
export function GeoSearch({
  onSelect,
  label = "Find a market",
  geoTypes,
  snapshot,
  placeholder = "Metro, county, state or school district",
}: {
  onSelect: (g: GeographyHit) => void;
  label?: string;
  geoTypes?: GeoType[];
  snapshot?: string | null;
  placeholder?: string;
}) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<GeographyHit[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [error, setError] = useState<string | null>(null);
  const id = useId();
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) {
      setHits([]);
      return;
    }
    const ctl = new AbortController();
    const t = setTimeout(async () => {
      try {
        const types = geoTypes ?? [undefined];
        const results = await Promise.all(
          types.map((gt) =>
            getJson<Envelope<GeographyHit[]>>(apiUrl("/geographies", { q: term, geo_type: gt, limit: 12, snapshot_id: snapshot }), ctl.signal),
          ),
        );
        // One entry per geography: the current vintage is listed first by the API.
        const seen = new Set<string>();
        const list = results
          .flatMap((r) => r.data)
          .filter((h) => {
            const k = `${h.geo_type}:${h.geo_id}`;
            if (seen.has(k)) return false;
            seen.add(k);
            return true;
          });
        setHits(list);
        setActive(list.length ? 0 : -1);
        setOpen(true);
        setError(null);
      } catch (e) {
        if ((e as Error).name !== "AbortError") setError((e as Error).message);
      }
    }, 200);
    return () => {
      clearTimeout(t);
      ctl.abort();
    };
  }, [q, geoTypes, snapshot]);

  const choose = (h: GeographyHit) => {
    onSelect(h);
    setQ("");
    setHits([]);
    setOpen(false);
  };

  return (
    <div className="relative w-full max-w-md">
      <label htmlFor={`${id}-input`} className="mb-1 block text-xs font-medium text-ink-2">
        {label}
      </label>
      <input
        ref={inputRef}
        id={`${id}-input`}
        role="combobox"
        aria-expanded={open && hits.length > 0}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={active >= 0 ? `${id}-opt-${active}` : undefined}
        className="w-full rounded-md border border-axis bg-surface px-3 py-1.5 text-sm"
        placeholder={placeholder}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setOpen(true);
            setActive((a) => Math.min(hits.length - 1, a + 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(0, a - 1));
          } else if (e.key === "Enter" && open && active >= 0 && hits[active]) {
            e.preventDefault();
            choose(hits[active]);
          } else if (e.key === "Escape") {
            setOpen(false);
          }
        }}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        onFocus={() => hits.length && setOpen(true)}
      />
      {error && <p className="mt-1 text-xs text-critical">Search failed: {error}</p>}
      {open && q.trim().length >= 2 && (
        <ul id={`${id}-list`} role="listbox" aria-label="Matching geographies" className="absolute z-20 mt-1 max-h-80 w-full overflow-auto rounded-md border border-axis bg-surface shadow-lg">
          {hits.length === 0 && <li className="px-3 py-2 text-sm text-ink-2">No matching geography in this snapshot</li>}
          {hits.map((h, i) => (
            <li
              key={`${h.geo_type}:${h.geo_id}`}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              className={`cursor-pointer px-3 py-1.5 text-sm ${i === active ? "bg-accent-soft" : ""}`}
              onMouseDown={(e) => {
                e.preventDefault();
                choose(h);
              }}
              onMouseEnter={() => setActive(i)}
            >
              <span className="font-medium">{h.name ?? h.geo_id}</span>
              <span className="ml-2 text-xs text-ink-2">
                {GEO_TYPE_LABEL[h.geo_type]} · {h.geo_id}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
