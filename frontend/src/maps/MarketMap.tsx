"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { Feature, FeatureCollection, Geometry } from "geojson";
import type { GeoJSONSource, Map as MlMap, MapLayerMouseEvent } from "maplibre-gl";
import { formatMoe, formatObservationValue, missingReasonText, RELIABILITY_TEXT } from "@/lib/format";
import { bboxIntersects, bboxOfGeometry, centroidOfBBox, REGION_BOUNDS, simplifyGeometry, type BBox, type MapRegionPreset } from "@/maps/geometryScale";
import type { MapData, MapValue } from "@/types/api";

// Sequential grayscale ramp, light (low) to dark (high). White is "unavailable", never a data class: the lightest
// class is a visible gray, and every polygon keeps a gray outline so white areas read as empty, not as low values.
export const CLASS_COLORS = ["#d4d4d4", "#a8a8a8", "#7a7a7a", "#4a4a4a", "#141414"];
export const NA_COLOR = "#ffffff";
export const RELIABILITY_COLORS = { reliable: "#2b2b2b", use_caution: "#8c8c8c", unreliable: "#d4d4d4" };
export const AVAILABILITY_COLORS = { published: "#2b2b2b", null_suppressed: "#a8a8a8", absent: "#ffffff" };

export type MapOverlayMode = "value" | "reliability" | "availability";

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

const US_BOUNDS = REGION_BOUNDS.contiguous;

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
  regionPreset = "contiguous",
  overlayMode = "value",
  simplifyDetail = true,
  viewportCulling = false,
  showClusters = false,
  stateOverlays = null,
  onViewportStats,
  onSelect,
  label,
}: {
  boundaries: Boundaries;
  data: MapData;
  selectedId: string | null;
  focusPrefix?: string | null;
  regionPreset?: MapRegionPreset;
  overlayMode?: MapOverlayMode;
  simplifyDetail?: boolean;
  viewportCulling?: boolean;
  showClusters?: boolean;
  stateOverlays?: Boundaries | null;
  onViewportStats?: (stats: { rendered: number; total: number; zoom: number; simplifiedTolerance: number }) => void;
  onSelect: (geoId: string, name: string) => void;
  label: string;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const [ready, setReady] = useState(false);
  const [hover, setHover] = useState<Hover | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [painted, setPainted] = useState(false);
  const [viewZoom, setViewZoom] = useState(3.5);
  const [viewBBox, setViewBBox] = useState<BBox | null>(null);
  const byId = useRef(new Map<string, MapValue>());
  const lastViewKey = useRef<string>("");
  const simplifyCache = useRef<{ source: Feature<Geometry, Props>[] | null; byTol: Map<number, (Geometry | null)[]> }>({
    source: null,
    byTol: new Map(),
  });
  const cullRef = useRef(viewportCulling);
  cullRef.current = viewportCulling;
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const onStatsRef = useRef(onViewportStats);
  onStatsRef.current = onViewportStats;

  const featureBoxes = useMemo(
    () => boundaries.features.map((f) => bboxOfGeometry(f.geometry)),
    [boundaries.features],
  );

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
            sources: {
              geo: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
              stateLines: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
              centroids: { type: "geojson", data: { type: "FeatureCollection", features: [] }, cluster: true, clusterMaxZoom: 7, clusterRadius: 34 },
            },
            layers: [
              { id: "bg", type: "background", paint: { "background-color": "#ffffff" } },
              {
                id: "fill",
                type: "fill",
                source: "geo",
                paint: {
                  "fill-color": ["get", "fillColor"],
                  "fill-opacity": ["case", ["==", ["get", "dimmed"], 1], 0.25, 1],
                },
              },
              { id: "outline", type: "line", source: "geo", paint: { "line-color": "#c4c4c4", "line-width": 0.4 } },
              { id: "state-border", type: "line", source: "stateLines", paint: { "line-color": "#0a0a0a", "line-width": 0.8, "line-opacity": 0.7 } },
              // Selection: a white casing under a black line, visible on every gray class.
              { id: "selected-casing", type: "line", source: "geo", filter: ["==", ["get", "geo_id"], ""], paint: { "line-color": "#ffffff", "line-width": 5 } },
              { id: "selected", type: "line", source: "geo", filter: ["==", ["get", "geo_id"], ""], paint: { "line-color": "#0a0a0a", "line-width": 2.5 } },
              {
                id: "clusters",
                type: "circle",
                source: "centroids",
                filter: ["has", "point_count"],
                paint: {
                  "circle-color": "#0a0a0a",
                  "circle-opacity": 0.75,
                  "circle-radius": ["step", ["get", "point_count"], 11, 20, 15, 80, 20],
                  "circle-stroke-width": 1,
                  "circle-stroke-color": "#ffffff",
                },
              },
              {
                id: "cluster-pts",
                type: "circle",
                source: "centroids",
                filter: ["!", ["has", "point_count"]],
                paint: { "circle-color": "#ffffff", "circle-radius": 3.5, "circle-stroke-width": 1.5, "circle-stroke-color": "#0a0a0a" },
              },
            ],
          },
          bounds: REGION_BOUNDS[regionPreset] ?? US_BOUNDS,
          fitBoundsOptions: { padding: 14 },
          attributionControl: { compact: true, customAttribution: "U.S. Census Bureau cartographic boundaries" },
          dragRotate: false,
          pitchWithRotate: false,
        });
        m.touchZoomRotate.disableRotation();
        m.addControl(new ml.NavigationControl({ showCompass: false }), "top-right");
        m.on("load", () => {
          if (disposed) return;
          const b = m.getBounds();
          setViewZoom(Number(m.getZoom().toFixed(1)));
          if (cullRef.current) setViewBBox([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]);
          setReady(true);
        });
        m.on("moveend", () => {
          if (disposed) return;
          const z = m.getZoom();
          setViewZoom((prev) => {
            const nextBucket = z < 4 ? 0 : z < 5.5 ? 1 : 2;
            const prevBucket = prev < 4 ? 0 : prev < 5.5 ? 1 : 2;
            return nextBucket !== prevBucket ? Number(z.toFixed(1)) : prev;
          });
          if (cullRef.current) {
            const b = m.getBounds();
            setViewBBox([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]);
          }
        });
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
    if (!ready || !viewportCulling || !map.current) return;
    const b = map.current.getBounds();
    setViewBBox([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]);
  }, [ready, viewportCulling]);

  useEffect(() => {
    if (!ready || !map.current) return;
    const stateSrc = map.current.getSource("stateLines") as GeoJSONSource | undefined;
    stateSrc?.setData(stateOverlays ?? { type: "FeatureCollection", features: [] });
  }, [ready, stateOverlays]);

  useEffect(() => {
    byId.current = new Map(data.values.map((v) => [v.geo_id, v]));
    if (!ready || !map.current) return;

    const tol = simplifyDetail && boundaries.features.length > 100 && viewZoom < 5.5 ? (viewZoom < 4 ? 0.045 : 0.018) : 0;
    if (simplifyCache.current.source !== boundaries.features) {
      simplifyCache.current = { source: boundaries.features, byTol: new Map() };
    }
    let cachedGeoms = simplifyCache.current.byTol.get(tol);
    if (!cachedGeoms) {
      cachedGeoms =
        tol > 0
          ? boundaries.features.map((f) => (f.geometry ? simplifyGeometry(f.geometry, tol) : f.geometry))
          : boundaries.features.map((f) => f.geometry);
      simplifyCache.current.byTol.set(tol, cachedGeoms);
    }
    const padBox: BBox | null =
      viewportCulling && viewBBox
        ? [viewBBox[0] - 0.5, viewBBox[1] - 0.5, viewBBox[2] + 0.5, viewBBox[3] + 0.5]
        : null;

    const features: Feature<Geometry, Props & { cls: number; dimmed: number; fillColor: string }>[] = [];
    const centroidFeatures: Feature<Geometry, { geo_id: string; name: string }>[] = [];

    for (let i = 0; i < boundaries.features.length; i++) {
      const f = boundaries.features[i];
      const box = featureBoxes[i];
      if (padBox && !bboxIntersects(box, padBox)) continue;

      const v = byId.current.get(f.properties.geo_id);
      const cls = classOf(v?.value, data.breaks);
      const dimmed = focusPrefix ? (f.properties.geo_id.startsWith(focusPrefix) ? 0 : 1) : 0;
      let fillColor = cls >= 0 ? CLASS_COLORS[cls] : NA_COLOR;
      if (overlayMode === "reliability") {
        fillColor = v?.reliability ? RELIABILITY_COLORS[v.reliability] : NA_COLOR;
      } else if (overlayMode === "availability") {
        fillColor = !v ? AVAILABILITY_COLORS.absent : v.value === null ? AVAILABILITY_COLORS.null_suppressed : AVAILABILITY_COLORS.published;
      }
      features.push({ ...f, geometry: cachedGeoms[i] ?? f.geometry, properties: { ...f.properties, cls, dimmed, fillColor } });

      if (showClusters && v && v.value !== null) {
        const pt = centroidOfBBox(box);
        if (pt) {
          centroidFeatures.push({
            type: "Feature",
            geometry: { type: "Point", coordinates: pt },
            properties: { geo_id: f.properties.geo_id, name: f.properties.name },
          });
        }
      }
    }

    setPainted(false);
    const m = map.current;
    (m.getSource("geo") as GeoJSONSource).setData({ type: "FeatureCollection", features });
    const centroidSrc = m.getSource("centroids") as GeoJSONSource | undefined;
    if (centroidSrc) {
      centroidSrc.setData({ type: "FeatureCollection", features: showClusters ? centroidFeatures : [] });
    }

    onStatsRef.current?.({
      rendered: features.length,
      total: boundaries.features.length,
      zoom: viewZoom,
      simplifiedTolerance: tol,
    });

    const viewKey = `${boundaries.features.length}:${focusPrefix ?? ""}:${regionPreset}`;
    if (lastViewKey.current !== viewKey) {
      lastViewKey.current = viewKey;
      if (focusPrefix) {
        const subset = boundaries.features.filter((f) => f.properties.geo_id.startsWith(focusPrefix));
        const b = boundsOfFeatures(subset);
        if (b) m.fitBounds(b, { padding: 24, duration: 300 });
      } else {
        m.fitBounds(REGION_BOUNDS[regionPreset] ?? US_BOUNDS, { padding: 14, duration: 300 });
      }
    }
    const done = () => setPainted(true);
    m.once("idle", done);
    return () => {
      m.off("idle", done);
    };
  }, [ready, boundaries, featureBoxes, data, focusPrefix, regionPreset, overlayMode, simplifyDetail, viewportCulling, viewportCulling ? viewBBox : null, viewZoom, showClusters]);

  useEffect(() => {
    if (ready && map.current) {
      for (const id of ["selected-casing", "selected"]) map.current.setFilter(id, ["==", ["get", "geo_id"], selectedId ?? ""]);
    }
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
                {formatObservationValue(hover.v.value, hover.v.unit, undefined, data.metric)} {formatMoe(hover.v.moe, hover.v.unit) ?? ""}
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
