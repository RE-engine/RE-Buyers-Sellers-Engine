"use client";

import { useEffect, useRef, useState } from "react";
import type { Feature, FeatureCollection, Geometry } from "geojson";
import type { GeoJSONSource, Map as MlMap, MapLayerMouseEvent } from "maplibre-gl";
import { formatMoe, formatValue, missingReasonText, RELIABILITY_TEXT } from "@/lib/format";
import type { MapData, MapValue } from "@/types/api";

// Sequential institutional navy-to-ice-cyan ramp; dark slate is "unavailable", never a data class.
export const CLASS_COLORS = ["#16324f", "#1e5185", "#2974bd", "#4ca1e6", "#9ad0ff"];
export const NA_COLOR = "#1a202c";

/** Quintile class of a value: the number of breaks it exceeds (0-4); -1 when unavailable. */
export function classOf(value: number | null | undefined, breaks: number[]): number {
  if (value === null || value === undefined) return -1;
  if (!breaks.length) return 2;
  return breaks.filter((b) => value > b).length;
}

type Props = { geo_id: string; name: string };
export type Boundaries = FeatureCollection<Geometry, Props>;

interface Hover {
  x: number;
  y: number;
  name: string;
  v: MapValue | undefined;
}

const US_BOUNDS: [number, number, number, number] = [-125, 24, -66.5, 49.5];

function boundsOfFeatures(features: Feature<Geometry, Props>[]): [number, number, number, number] | null {
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  const walk = (coords: unknown) => {
    if (!Array.isArray(coords)) return;
    if (typeof coords[0] === "number" && typeof coords[1] === "number") {
      if (coords[0] < minX) minX = coords[0];
      if (coords[0] > maxX) maxX = coords[0];
      if (coords[1] < minY) minY = coords[1];
      if (coords[1] > maxY) maxY = coords[1];
      return;
    }
    for (const c of coords) walk(c);
  };
  for (const f of features) {
    if (f.geometry && "coordinates" in f.geometry) walk(f.geometry.coordinates);
  }
  if (!Number.isFinite(minX)) return null;
  return [minX, minY, maxX, maxY];
}

/**
 * Choropleth over local GeoJSON. No basemap tiles, fonts or sprites are fetched: the style is a background plus our own
 * boundaries, so the map works offline. Values are joined by GEOID; a geography absent from the release is "Unavailable".
 */
export function MarketMap({
  boundaries,
  data,
  selectedId,
  focusPrefix,
  onSelect,
  label,
}: {
  boundaries: Boundaries;
  data: MapData;
  selectedId: string | null;
  focusPrefix?: string | null;
  onSelect: (geoId: string, name: string) => void;
  label: string;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const [ready, setReady] = useState(false);
  const [hover, setHover] = useState<Hover | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [painted, setPainted] = useState(false);
  const byId = useRef(new Map<string, MapValue>());
  const lastViewKey = useRef<string>("");
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    let disposed = false;
    (async () => {
      try {
        const ml = await import("maplibre-gl");
        if (disposed || !el.current) return;
        ml.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");
        const m = new ml.Map({
          container: el.current,
          style: {
            version: 8,
            sources: { geo: { type: "geojson", data: { type: "FeatureCollection", features: [] } } },
            layers: [
              { id: "bg", type: "background", paint: { "background-color": "#090c10" } },
              {
                id: "fill",
                type: "fill",
                source: "geo",
                paint: {
                  "fill-color": ["match", ["get", "cls"], 0, CLASS_COLORS[0], 1, CLASS_COLORS[1], 2, CLASS_COLORS[2], 3, CLASS_COLORS[3], 4, CLASS_COLORS[4], NA_COLOR],
                  "fill-opacity": ["case", ["==", ["get", "dimmed"], 1], 0.25, 0.95],
                },
              },
              { id: "outline", type: "line", source: "geo", paint: { "line-color": "#0e131b", "line-width": 0.55 } },
              { id: "selected", type: "line", source: "geo", filter: ["==", ["get", "geo_id"], ""], paint: { "line-color": "#f0883e", "line-width": 2.5 } },
            ],
          },
          bounds: US_BOUNDS,
          fitBoundsOptions: { padding: 14 },
          attributionControl: { compact: true, customAttribution: "U.S. Census Bureau cartographic boundaries" },
          dragRotate: false,
          pitchWithRotate: false,
        });
        m.touchZoomRotate.disableRotation();
        m.addControl(new ml.NavigationControl({ showCompass: false }), "top-right");
        m.on("load", () => !disposed && setReady(true));
        m.on("error", (e) => console.warn("map error", e.error?.message));
        m.on("mousemove", "fill", (e: MapLayerMouseEvent) => {
          const f = e.features?.[0];
          if (!f) return;
          m.getCanvas().style.cursor = "pointer";
          const id = String(f.properties.geo_id);
          setHover({ x: e.point.x, y: e.point.y, name: String(f.properties.name), v: byId.current.get(id) });
        });
        m.on("mouseleave", "fill", () => {
          m.getCanvas().style.cursor = "";
          setHover(null);
        });
        m.on("click", "fill", (e: MapLayerMouseEvent) => {
          const f = e.features?.[0];
          if (f) onSelectRef.current(String(f.properties.geo_id), String(f.properties.name));
        });
        map.current = m;
      } catch (e) {
        setFailed((e as Error).message || "WebGL is not available");
      }
    })();
    return () => {
      disposed = true;
      map.current?.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    byId.current = new Map(data.values.map((v) => [v.geo_id, v]));
    if (!ready || !map.current) return;
    const features = boundaries.features.map((f) => {
      const v = byId.current.get(f.properties.geo_id);
      const dimmed = focusPrefix ? (f.properties.geo_id.startsWith(focusPrefix) ? 0 : 1) : 0;
      return { ...f, properties: { ...f.properties, cls: classOf(v?.value, data.breaks), dimmed } };
    });
    setPainted(false);
    const m = map.current;
    (m.getSource("geo") as GeoJSONSource).setData({ type: "FeatureCollection", features });
    const viewKey = `${boundaries.features.length}:${focusPrefix ?? ""}`;
    if (lastViewKey.current !== viewKey) {
      lastViewKey.current = viewKey;
      if (focusPrefix) {
        const subset = boundaries.features.filter((f) => f.properties.geo_id.startsWith(focusPrefix));
        const b = boundsOfFeatures(subset);
        if (b) m.fitBounds(b, { padding: 24, duration: 300 });
      } else {
        m.fitBounds(US_BOUNDS, { padding: 14, duration: 300 });
      }
    }
    const done = () => setPainted(true);
    m.once("idle", done);
    return () => {
      m.off("idle", done);
    };
  }, [ready, boundaries, data, focusPrefix]);

  useEffect(() => {
    if (ready && map.current) map.current.setFilter("selected", ["==", ["get", "geo_id"], selectedId ?? ""]);
  }, [ready, selectedId]);

  if (failed) {
    return <p className="rounded border border-line bg-surface p-4 text-sm">The map could not start ({failed}). Use the table view below.</p>;
  }
  return (
    <div className="relative">
      <div
        ref={el}
        className="h-[clamp(18rem,56svh,36rem)] w-full overflow-hidden rounded border border-line"
        role="region"
        aria-label={`${label}. Map; the table view below lists every value.`}
        data-testid="market-map"
        data-state={painted ? "painted" : "loading"}
      />
      {hover && (
        <div
          role="tooltip"
          className="pointer-events-none absolute z-10 max-w-xs rounded border border-axis bg-surface px-2.5 py-1.5 text-xs shadow-xl"
          style={{ left: hover.x + 12, top: hover.y + 12 }}
        >
          <div className="font-semibold text-ink">{hover.name}</div>
          {hover.v ? (
            <>
              <div className="tabular font-medium text-accent">
                {formatValue(hover.v.value, hover.v.unit)} {formatMoe(hover.v.moe, hover.v.unit) ?? ""}
              </div>
              {hover.v.value === null && <div className="text-ink-2">{missingReasonText(hover.v.missing_reason)}</div>}
              {hover.v.reliability && <div className="text-ink-2">{RELIABILITY_TEXT[hover.v.reliability]}</div>}
            </>
          ) : (
            <div className="text-ink-2">Unavailable: not in this release</div>
          )}
        </div>
      )}
    </div>
  );
}
