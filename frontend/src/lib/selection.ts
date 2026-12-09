"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo } from "react";
import type { ExtendedGeoType, GeoType } from "@/types/api";

// The selected geography, availability date and snapshot live in the URL, so every page, the map, charts,
// exports and a shared link all read the same selection.
export interface GeoRef {
  type: GeoType;
  id: string;
}

export interface ExtendedGeoRef {
  type: ExtendedGeoType;
  id: string;
}

const GEO_RE = /^(nation|region|census_division|state|county|metro|metro_division|school_district_unified|school_district_elementary|school_district_secondary):(\d{1,12})$/;
const EXTENDED_GEO_RE =
  /^(nation|region|census_division|state|county|metro|metro_division|micro|county_subdivision|place|zcta|zip|zip3|tract|block_group|permit_office|school_district_unified|school_district_elementary|school_district_secondary|attendance_zone|parcel):([A-Za-z0-9._-]{1,40})$/;
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const SNAP_RE = /^snap-[0-9a-f]{16}$/;
const SHARED = ["geo", "as_of", "snapshot"] as const;

export function parseGeo(s: string | null | undefined): GeoRef | null {
  const m = s ? GEO_RE.exec(s) : null;
  return m ? { type: m[1] as GeoType, id: m[2] } : null;
}

export function parseExtendedGeo(s: string | null | undefined): ExtendedGeoRef | null {
  const m = s ? EXTENDED_GEO_RE.exec(s) : null;
  return m ? { type: m[1] as ExtendedGeoType, id: m[2] } : null;
}

export const geoKey = (g: GeoRef) => `${g.type}:${g.id}`;

export interface Selection {
  geo: GeoRef | null;
  asOf: string | null;
  snapshot: string | null;
  /** Params every API call takes: the snapshot and, where supported, the availability cutoff. */
  apiParams: { snapshot_id: string | null; as_of: string | null };
  get: (key: string) => string | null;
  getAll: (key: string) => string[];
  /** Replace query params on the current page (null removes). */
  update: (changes: Record<string, string | null>) => void;
  /** A link to another page that carries the shared selection along. */
  href: (path: string, extra?: Record<string, string | null>) => string;
}

export function useSelection(): Selection {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const geo = parseGeo(params.get("geo"));
  const asOfRaw = params.get("as_of");
  const asOf = asOfRaw && DATE_RE.test(asOfRaw) ? asOfRaw : null;
  const snapRaw = params.get("snapshot");
  const snapshot = snapRaw && SNAP_RE.test(snapRaw) ? snapRaw : null;

  const update = useCallback(
    (changes: Record<string, string | null>) => {
      // Start from the live URL, not the render-time params: two quick updates must not overwrite each other.
      const q = new URLSearchParams(typeof window === "undefined" ? params.toString() : window.location.search);
      for (const [k, v] of Object.entries(changes)) {
        if (v === null || v === "") q.delete(k);
        else q.set(k, v);
      }
      const s = q.toString();
      const url = `${pathname}${s ? `?${s}` : ""}`;
      // Native history updates are synchronous and Next.js syncs them into useSearchParams.
      if (typeof window !== "undefined") window.history.replaceState(null, "", url);
      else router.replace(url, { scroll: false });
    },
    [params, router, pathname],
  );

  const href = useCallback(
    (path: string, extra: Record<string, string | null> = {}) => {
      const q = new URLSearchParams();
      for (const k of SHARED) {
        const v = params.get(k);
        if (v) q.set(k, v);
      }
      for (const [k, v] of Object.entries(extra)) {
        if (v === null) q.delete(k);
        else q.set(k, v);
      }
      const s = q.toString();
      const [base, hash] = path.split("#");
      return `${base}${s ? `?${s}` : ""}${hash ? `#${hash}` : ""}`;
    },
    [params],
  );

  return useMemo(
    () => ({ geo, asOf, snapshot, apiParams: { snapshot_id: snapshot, as_of: asOf }, get: (k: string) => params.get(k), getAll: (k: string) => params.getAll(k), update, href }),
    // geo, asOf and snapshot are derived from params, whose identity changes whenever the URL does.
    [params, update, href],
  );
}
