"use client";

import { useEffect, useRef, useState } from "react";
import type { FeatureCollection, Geometry } from "geojson";
import type { GeoJSONSource, Map as MlMap, MapLayerMouseEvent } from "maplibre-gl";
import { formatMoe, formatValue, missingReasonText, RELIABILITY_TEXT } from "@/lib/format";
import type { MapData, MapValue } from "@/types/api";

// Sequential one-hue ramp (light -> dark) from the reference palette; gray is "unavailable", never a data class.
export const CLASS_COLORS = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"];
export const NA_COLOR = "#dcdcdc";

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

/**
 * Choropleth over local GeoJSON. No basemap tiles, fonts or sprites are fetched: the style is a background plus our own
 * boundaries, so the map works offline. Values are joined by GEOID; a geography absent from the release is "Unavailable".
 */
export function MarketMap({
  boundaries,
  data,
  selectedId,
  onSelect,
  label,
}: {
  boundaries: Boundaries;
  data: MapData;
  selectedId: string | null;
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
              { id: "bg", type: "background", paint: { "background-color": "#f2f4f7" } },
              {
                id: "fill",
                type: "fill",
                source: "geo",
                paint: {
                  "fill-color": ["match", ["get", "cls"], 0, CLASS_COLORS[0], 1, CLASS_COLORS[1], 2, CLASS_COLORS[2], 3, CLASS_COLORS[3], 4, CLASS_COLORS[4], NA_COLOR],
                },
              },
              { id: "outline", type: "line", source: "geo", paint: { "line-color": "#ffffff", "line-width": 0.4 } },
              { id: "selected", type: "line", source: "geo", filter: ["==", ["get", "geo_id"], ""], paint: { "line-color": "#191919", "line-width": 2.5 } },
            ],
          },
          bounds: US_BOUNDS,
          fitBoundsOptions: { padding: 10 },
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
      return { ...f, properties: { ...f.properties, cls: classOf(v?.value, data.breaks) } };
    });
    setPainted(false);
    const m = map.current;
    (m.getSource("geo") as GeoJSONSource).setData({ type: "FeatureCollection", features });
    const done = () => setPainted(true); // idle = data processed by the worker and drawn
    m.once("idle", done);
    return () => {
      m.off("idle", done);
    };
  }, [ready, boundaries, data]);

  useEffect(() => {
    if (ready && map.current) map.current.setFilter("selected", ["==", ["get", "geo_id"], selectedId ?? ""]);
  }, [ready, selectedId]);

  if (failed) {
    return <p className="rounded-md border border-line bg-surface p-4 text-sm">The map could not start ({failed}). Use the table view below.</p>;
  }
  return (
    <div className="relative">
      <div ref={el} className="h-[480px] w-full overflow-hidden rounded-lg border border-line" role="region" aria-label={`${label}. Map; the table view below lists every value.`} data-testid="market-map" data-state={painted ? "painted" : "loading"} />
      {hover && (
        <div
          role="tooltip"
          className="pointer-events-none absolute z-10 max-w-xs rounded-md border border-line bg-surface px-2 py-1 text-xs shadow"
          style={{ left: hover.x + 12, top: hover.y + 12 }}
        >
          <div className="font-semibold">{hover.name}</div>
          {hover.v ? (
            <>
              <div>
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
