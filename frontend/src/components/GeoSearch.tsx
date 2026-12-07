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
  placeholder = "Metro, county, state, or school district…",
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
  const [loading, setLoading] = useState(false);
  const id = useId();
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const term = q.trim();
    setHits([]);
    setActive(-1);
    setError(null);
    setLoading(term.length >= 2);
    if (term.length < 2) {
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
      } catch (e) {
        if ((e as Error).name !== "AbortError") setError((e as Error).message);
      } finally {
        if (!ctl.signal.aborted) setLoading(false);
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
      <label htmlFor={`${id}-input`} className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-ink-2">
        {label}
      </label>
      <input
        ref={inputRef}
        id={`${id}-input`}
        role="combobox"
        aria-expanded={open && hits.length > 0}
        aria-controls={open && hits.length ? `${id}-list` : undefined}
        aria-autocomplete="list"
        aria-activedescendant={open && active >= 0 ? `${id}-opt-${active}` : undefined}
        className="w-full rounded border border-axis bg-surface px-3 py-1.5 text-sm text-ink"
        placeholder={placeholder}
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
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
        onFocus={() => setOpen(true)}
      />
      {error && (
        <p role="alert" className="mt-1 text-xs text-critical">
          Search failed: {error}
        </p>
      )}
      {open && q.trim().length >= 2 && !error && !hits.length && (
        <p role="status" className="mt-1 text-xs text-ink-2">
          {loading ? "Searching markets…" : "No matching geography in this snapshot"}
        </p>
      )}
      {open && hits.length > 0 && (
        <ul id={`${id}-list`} role="listbox" aria-label="Matching geographies" className="absolute z-30 mt-1 max-h-80 w-full overflow-auto rounded border border-axis bg-surface shadow-xl">
          {hits.map((h, i) => (
            <li
              key={`${h.geo_type}:${h.geo_id}`}
              id={`${id}-opt-${i}`}
              role="option"
              aria-selected={i === active}
              className={`flex cursor-pointer items-center justify-between gap-2 px-3 py-1.5 text-xs ${i === active ? "bg-accent-soft text-ink" : "text-ink"}`}
              onMouseDown={(e) => {
                e.preventDefault();
                choose(h);
              }}
              onMouseEnter={() => setActive(i)}
            >
              <span className="font-medium text-sm">{h.name ?? h.geo_id}</span>
              <span className="shrink-0 font-mono text-[11px] text-ink-2">
                {GEO_TYPE_LABEL[h.geo_type]} · {h.geo_id}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
