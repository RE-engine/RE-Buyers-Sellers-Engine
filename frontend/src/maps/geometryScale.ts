import type { Feature, Geometry } from "geojson";

export type BBox = [number, number, number, number];
export type MapRegionPreset = "contiguous" | "all_us" | "alaska" | "hawaii" | "puerto_rico";

export const REGION_BOUNDS: Record<MapRegionPreset, BBox> = {
  contiguous: [-125, 24, -66.5, 49.5],
  all_us: [-172, 17.5, -65, 71.5],
  alaska: [-170, 51, -129, 71.5],
  hawaii: [-160.5, 18.8, -154.7, 22.4],
  puerto_rico: [-67.4, 17.8, -65.2, 18.6],
};

export function bboxOfGeometry(geometry: Geometry | null | undefined): BBox | null {
  if (!geometry || !("coordinates" in geometry)) return null;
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
  walk(geometry.coordinates);
  return Number.isFinite(minX) ? [minX, minY, maxX, maxY] : null;
}

export function bboxIntersects(a: BBox | null, b: BBox): boolean {
  if (!a) return true;
  return a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1];
}

export function centroidOfBBox(b: BBox | null): [number, number] | null {
  if (!b) return null;
  return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2];
}

function simplifyRing(ring: number[][], sqTol: number): number[][] {
  if (ring.length <= 5 || sqTol <= 0) return ring;
  const out: number[][] = [ring[0]];
  let prev = ring[0];
  for (let i = 1; i < ring.length - 1; i++) {
    const pt = ring[i];
    const dx = pt[0] - prev[0];
    const dy = pt[1] - prev[1];
    if (dx * dx + dy * dy >= sqTol) {
      out.push(pt);
      prev = pt;
    }
  }
  out.push(ring[ring.length - 1]);
  return out.length >= 4 ? out : ring.slice(0, Math.min(4, ring.length));
}

/**
 * Fast radial-distance coordinate simplification for large polygon collections.
 * Preserves topology closure and drops sub-pixel vertices at national zoom levels.
 */
export function simplifyGeometry(geometry: Geometry, toleranceDeg: number): Geometry {
  if (toleranceDeg <= 0) return geometry;
  const sqTol = toleranceDeg * toleranceDeg;
  if (geometry.type === "Polygon") {
    return {
      type: "Polygon",
      coordinates: geometry.coordinates.map((ring) => simplifyRing(ring, sqTol)),
    };
  }
  if (geometry.type === "MultiPolygon") {
    return {
      type: "MultiPolygon",
      coordinates: geometry.coordinates.map((poly) => poly.map((ring) => simplifyRing(ring, sqTol))),
    };
  }
  return geometry;
}

export function simplifyFeatures<P extends Record<string, unknown>>(
  features: Feature<Geometry, P>[],
  toleranceDeg: number,
): Feature<Geometry, P>[] {
  if (toleranceDeg <= 0) return features;
  return features.map((f) => ({
    ...f,
    geometry: f.geometry ? simplifyGeometry(f.geometry, toleranceDeg) : f.geometry,
  }));
}
