"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { parseExtendedGeo, parseGeo } from "@/lib/selection";

export const WORKSPACE_STORAGE_KEY = "re_analyst_workspace_v1";
const LEGACY_COMPARES_KEY = "re_saved_comparisons_v1";

export type ScreenGeoType = "metro" | "county" | "state";
export type ScreenReliabilityMode = "exclude_unreliable" | "reliable_only" | "all";

export interface ScreenerRule {
  id: string;
  metric: string;
  category: string;
  product: string | null;
  min: string;
  max: string;
}

export interface ScreenerConfig {
  geoType: ScreenGeoType;
  state: string | null;
  minPop: number;
  includeMissingPop: boolean;
  reliabilityMode: ScreenReliabilityMode;
  requireAllPresent: boolean;
  watchlistOnly: boolean;
  rules: ScreenerRule[];
  extraColumns: string[];
  sortBy: string;
  sortDir: "asc" | "desc";
}

export interface WatchlistItem {
  geo: string;
  label: string;
  addedAt: string;
}

export interface RecentMarket {
  geo: string;
  label: string;
  visitedAt: string;
}

export interface SavedComparisonItem {
  id: string;
  label: string;
  geos: string[];
  metric: string;
  savedAt: string;
}

export interface SavedScreenItem {
  id: string;
  label: string;
  config: ScreenerConfig;
  savedAt: string;
}

export interface ResearchBookmark {
  id: string;
  title: string;
  href: string;
  savedAt: string;
}

export interface WorkspacePreferences {
  defaultGeoType: ScreenGeoType;
  defaultMinPop: number;
  excludeUnreliableByDefault: boolean;
  compactDensity: boolean;
  /** Watchlist monitor: smallest absolute change (percent) worth flagging. */
  watchThresholdPct: number;
}

export interface WorkspaceState {
  version: 1;
  watchlist: WatchlistItem[];
  recentMarkets: RecentMarket[];
  savedComparisons: SavedComparisonItem[];
  savedScreens: SavedScreenItem[];
  bookmarks: ResearchBookmark[];
  notes: Record<string, { text: string; updatedAt: string }>;
  preferences: WorkspacePreferences;
}

export const DEFAULT_PREFERENCES: WorkspacePreferences = {
  defaultGeoType: "metro",
  defaultMinPop: 50_000,
  excludeUnreliableByDefault: true,
  compactDensity: false,
  watchThresholdPct: 2,
};

export const INITIAL_WORKSPACE: WorkspaceState = {
  version: 1,
  watchlist: [],
  recentMarkets: [],
  savedComparisons: [],
  savedScreens: [],
  bookmarks: [],
  notes: {},
  preferences: DEFAULT_PREFERENCES,
};

export const DEFAULT_SCREENER_CONFIG: ScreenerConfig = {
  geoType: "metro",
  state: null,
  minPop: 50_000,
  includeMissingPop: false,
  reliabilityMode: "exclude_unreliable",
  requireAllPresent: false,
  watchlistOnly: false,
  rules: [
    { id: "r1", metric: "acs_median_home_value", category: "", product: null, min: "", max: "550000" },
    { id: "r2", metric: "acs_median_household_income", category: "", product: null, min: "65000", max: "" },
    { id: "r3", metric: "acs_price_to_income", category: "", product: null, min: "", max: "5.5" },
  ],
  extraColumns: ["irs_net_migration_rate_filer", "bps_units_total"],
  sortBy: "population",
  sortDir: "desc",
};

function sanitizeString(s: unknown, maxLen: number): string {
  if (typeof s !== "string") return "";
  return s.slice(0, maxLen).trim();
}

function validateScreenerRule(raw: unknown, idx: number): ScreenerRule | null {
  if (!raw || typeof raw !== "object") return null;
  const o = raw as Record<string, unknown>;
  const metric = sanitizeString(o.metric, 64);
  if (!/^[a-z0-9_]{1,64}$/.test(metric)) return null;
  const cat = sanitizeString(o.category, 64);
  const prod = o.product === null || o.product === undefined ? null : sanitizeString(o.product, 24);
  return {
    id: sanitizeString(o.id, 32) || `r-${idx}`,
    metric,
    category: cat,
    product: prod && /^[a-z0-9_]{1,24}$/.test(prod) ? prod : null,
    min: sanitizeString(o.min, 24),
    max: sanitizeString(o.max, 24),
  };
}

export function validateScreenerConfig(raw: unknown): ScreenerConfig {
  if (!raw || typeof raw !== "object") return DEFAULT_SCREENER_CONFIG;
  const o = raw as Record<string, unknown>;
  const geoType: ScreenGeoType = o.geoType === "county" || o.geoType === "state" || o.geoType === "metro" ? o.geoType : "metro";
  const state = typeof o.state === "string" && /^\d{2}$/.test(o.state) ? o.state : null;
  const minPop = typeof o.minPop === "number" && Number.isFinite(o.minPop) && o.minPop >= 0 ? Math.round(o.minPop) : 0;
  const reliabilityMode: ScreenReliabilityMode =
    o.reliabilityMode === "all" || o.reliabilityMode === "reliable_only" || o.reliabilityMode === "exclude_unreliable"
      ? o.reliabilityMode
      : "exclude_unreliable";
  const rulesRaw = Array.isArray(o.rules) ? o.rules.slice(0, 6) : [];
  const rules = rulesRaw.map(validateScreenerRule).filter((r): r is ScreenerRule => r !== null);
  const extraColumns = Array.isArray(o.extraColumns)
    ? o.extraColumns.filter((c): c is string => typeof c === "string" && /^[a-z0-9_]{1,64}$/.test(c)).slice(0, 6)
    : [];
  return {
    geoType,
    state,
    minPop,
    includeMissingPop: Boolean(o.includeMissingPop),
    reliabilityMode,
    requireAllPresent: Boolean(o.requireAllPresent),
    watchlistOnly: Boolean(o.watchlistOnly),
    rules: rules.length ? rules : DEFAULT_SCREENER_CONFIG.rules,
    extraColumns,
    sortBy: typeof o.sortBy === "string" ? o.sortBy.slice(0, 64) : "population",
    sortDir: o.sortDir === "asc" ? "asc" : "desc",
  };
}

/** Parse and strictly validate imported workspace configuration JSON (never accepts unsafe HTML/URLs or malformed shapes). */
export function parseWorkspaceJson(jsonText: string): { ok: true; state: WorkspaceState } | { ok: false; error: string } {
  let parsed: unknown;
  try {
    parsed = JSON.parse(jsonText);
  } catch {
    return { ok: false, error: "Invalid JSON syntax." };
  }
  if (!parsed || typeof parsed !== "object") {
    return { ok: false, error: "Workspace export must be a JSON object." };
  }
  const o = parsed as Record<string, unknown>;
  const watchlist: WatchlistItem[] = [];
  if (Array.isArray(o.watchlist)) {
    for (const item of o.watchlist.slice(0, 100)) {
      if (!item || typeof item !== "object") continue;
      const it = item as Record<string, unknown>;
      const g = sanitizeString(it.geo, 64);
      if (!parseExtendedGeo(g) || watchlist.some((w) => w.geo === g)) continue;
      watchlist.push({
        geo: g,
        label: sanitizeString(it.label, 120) || g,
        addedAt: sanitizeString(it.addedAt, 40) || new Date().toISOString(),
      });
    }
  }
  const recentMarkets: RecentMarket[] = [];
  if (Array.isArray(o.recentMarkets)) {
    for (const item of o.recentMarkets.slice(0, 20)) {
      if (!item || typeof item !== "object") continue;
      const it = item as Record<string, unknown>;
      const g = sanitizeString(it.geo, 64);
      if (!parseExtendedGeo(g) || recentMarkets.some((r) => r.geo === g)) continue;
      recentMarkets.push({
        geo: g,
        label: sanitizeString(it.label, 120) || g,
        visitedAt: sanitizeString(it.visitedAt, 40) || new Date().toISOString(),
      });
    }
  }
  const savedComparisons: SavedComparisonItem[] = [];
  if (Array.isArray(o.savedComparisons)) {
    for (const item of o.savedComparisons.slice(0, 50)) {
      if (!item || typeof item !== "object") continue;
      const it = item as Record<string, unknown>;
      const geos = Array.isArray(it.geos) ? it.geos.filter((x): x is string => typeof x === "string" && !!parseGeo(x)).slice(0, 5) : [];
      const metric = sanitizeString(it.metric, 64);
      if (geos.length < 2 || !/^[a-z0-9_]{1,64}$/.test(metric)) continue;
      savedComparisons.push({
        id: sanitizeString(it.id, 40) || `cmp-${savedComparisons.length}`,
        label: sanitizeString(it.label, 120) || `${geos.length} markets`,
        geos,
        metric,
        savedAt: sanitizeString(it.savedAt, 40) || new Date().toISOString(),
      });
    }
  }
  const savedScreens: SavedScreenItem[] = [];
  if (Array.isArray(o.savedScreens)) {
    for (const item of o.savedScreens.slice(0, 50)) {
      if (!item || typeof item !== "object") continue;
      const it = item as Record<string, unknown>;
      savedScreens.push({
        id: sanitizeString(it.id, 40) || `scr-${savedScreens.length}`,
        label: sanitizeString(it.label, 120) || "Screener preset",
        config: validateScreenerConfig(it.config),
        savedAt: sanitizeString(it.savedAt, 40) || new Date().toISOString(),
      });
    }
  }
  const bookmarks: ResearchBookmark[] = [];
  if (Array.isArray(o.bookmarks)) {
    for (const item of o.bookmarks.slice(0, 80)) {
      if (!item || typeof item !== "object") continue;
      const it = item as Record<string, unknown>;
      const href = sanitizeString(it.href, 400);
      if (!href.startsWith("/")) continue; // Prevent javascript: or external redirect injection
      bookmarks.push({
        id: sanitizeString(it.id, 40) || `bm-${bookmarks.length}`,
        title: sanitizeString(it.title, 120) || href,
        href,
        savedAt: sanitizeString(it.savedAt, 40) || new Date().toISOString(),
      });
    }
  }
  const notes: WorkspaceState["notes"] = {};
  if (o.notes && typeof o.notes === "object" && !Array.isArray(o.notes)) {
    for (const [k, v] of Object.entries(o.notes).slice(0, 100)) {
      if (!parseGeo(k) || !v || typeof v !== "object") continue;
      const txt = sanitizeString((v as Record<string, unknown>).text, 4000);
      if (!txt) continue;
      notes[k] = { text: txt, updatedAt: sanitizeString((v as Record<string, unknown>).updatedAt, 40) || new Date().toISOString() };
    }
  }
  const prefObj = o.preferences && typeof o.preferences === "object" ? (o.preferences as Record<string, unknown>) : {};
  const preferences: WorkspacePreferences = {
    defaultGeoType:
      prefObj.defaultGeoType === "county" || prefObj.defaultGeoType === "state" || prefObj.defaultGeoType === "metro"
        ? prefObj.defaultGeoType
        : "metro",
    defaultMinPop:
      typeof prefObj.defaultMinPop === "number" && Number.isFinite(prefObj.defaultMinPop) && prefObj.defaultMinPop >= 0
        ? Math.round(prefObj.defaultMinPop)
        : DEFAULT_PREFERENCES.defaultMinPop,
    excludeUnreliableByDefault:
      typeof prefObj.excludeUnreliableByDefault === "boolean"
        ? prefObj.excludeUnreliableByDefault
        : DEFAULT_PREFERENCES.excludeUnreliableByDefault,
    compactDensity: typeof prefObj.compactDensity === "boolean" ? prefObj.compactDensity : false,
    watchThresholdPct:
      typeof prefObj.watchThresholdPct === "number" && Number.isFinite(prefObj.watchThresholdPct) && prefObj.watchThresholdPct >= 0 && prefObj.watchThresholdPct <= 100
        ? prefObj.watchThresholdPct
        : DEFAULT_PREFERENCES.watchThresholdPct,
  };
  return {
    ok: true,
    state: { version: 1, watchlist, recentMarkets, savedComparisons, savedScreens, bookmarks, notes, preferences },
  };
}

export interface WorkspaceContextValue {
  state: WorkspaceState;
  isWatched: (geo: string) => boolean;
  toggleWatchlist: (geo: string, label: string) => void;
  recordRecent: (geo: string, label: string) => void;
  saveComparison: (label: string, geos: string[], metric: string) => void;
  deleteComparison: (id: string) => void;
  saveScreen: (label: string, config: ScreenerConfig) => void;
  deleteScreen: (id: string) => void;
  addBookmark: (title: string, href: string) => void;
  removeBookmark: (id: string) => void;
  setNote: (geo: string, text: string) => void;
  updatePreferences: (patch: Partial<WorkspacePreferences>) => void;
  importWorkspace: (jsonText: string) => { ok: true } | { ok: false; error: string };
  clearWorkspace: () => void;
}

const noop = () => {};
const WorkspaceContext = createContext<WorkspaceContextValue>({
  state: INITIAL_WORKSPACE,
  isWatched: () => false,
  toggleWatchlist: noop,
  recordRecent: noop,
  saveComparison: noop,
  deleteComparison: noop,
  saveScreen: noop,
  deleteScreen: noop,
  addBookmark: noop,
  removeBookmark: noop,
  setNote: noop,
  updatePreferences: noop,
  importWorkspace: () => ({ ok: false, error: "Workspace provider unavailable" }),
  clearWorkspace: noop,
});

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<WorkspaceState>(INITIAL_WORKSPACE);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
      if (raw) {
        const res = parseWorkspaceJson(raw);
        if (res.ok) {
          setState(res.state);
          return;
        }
      }
      // Migrate legacy saved comparisons from compare/page.tsx if present.
      const legacy = window.localStorage.getItem(LEGACY_COMPARES_KEY);
      if (legacy) {
        const parsed = JSON.parse(legacy) as { id: string; label: string; geos: string[]; metric: string }[];
        if (Array.isArray(parsed)) {
          setState((prev) => ({
            ...prev,
            savedComparisons: parsed
              .filter((c) => Array.isArray(c.geos) && c.geos.length >= 2)
              .slice(0, 20)
              .map((c) => ({ ...c, savedAt: new Date().toISOString() })),
          }));
        }
      }
    } catch {
      /* ignore localStorage failures */
    }
  }, []);

  const persist = useCallback((updater: (prev: WorkspaceState) => WorkspaceState) => {
    setState((prev) => {
      const next = updater(prev);
      try {
        window.localStorage.setItem(WORKSPACE_STORAGE_KEY, JSON.stringify(next));
      } catch {
        /* ignore quota errors */
      }
      return next;
    });
  }, []);

  const isWatched = useCallback((geo: string) => state.watchlist.some((w) => w.geo === geo), [state.watchlist]);

  const toggleWatchlist = useCallback(
    (geo: string, label: string) => {
      if (!parseExtendedGeo(geo)) return;
      persist((prev) => {
        const exists = prev.watchlist.some((w) => w.geo === geo);
        return {
          ...prev,
          watchlist: exists
            ? prev.watchlist.filter((w) => w.geo !== geo)
            : [{ geo, label: label || geo, addedAt: new Date().toISOString() }, ...prev.watchlist].slice(0, 100),
        };
      });
    },
    [persist],
  );

  const recordRecent = useCallback(
    (geo: string, label: string) => {
      if (!parseExtendedGeo(geo)) return;
      persist((prev) => {
        const filtered = prev.recentMarkets.filter((r) => r.geo !== geo);
        return {
          ...prev,
          recentMarkets: [{ geo, label: label || geo, visitedAt: new Date().toISOString() }, ...filtered].slice(0, 12),
        };
      });
    },
    [persist],
  );

  const saveComparison = useCallback(
    (label: string, geos: string[], metric: string) => {
      persist((prev) => ({
        ...prev,
        savedComparisons: [
          { id: String(Date.now()), label: label.trim() || `${geos.length} markets`, geos, metric, savedAt: new Date().toISOString() },
          ...prev.savedComparisons,
        ].slice(0, 50),
      }));
    },
    [persist],
  );

  const deleteComparison = useCallback(
    (id: string) => persist((prev) => ({ ...prev, savedComparisons: prev.savedComparisons.filter((c) => c.id !== id) })),
    [persist],
  );

  const saveScreen = useCallback(
    (label: string, config: ScreenerConfig) => {
      persist((prev) => ({
        ...prev,
        savedScreens: [
          { id: String(Date.now()), label: label.trim() || "Market screen", config: validateScreenerConfig(config), savedAt: new Date().toISOString() },
          ...prev.savedScreens,
        ].slice(0, 50),
      }));
    },
    [persist],
  );

  const deleteScreen = useCallback(
    (id: string) => persist((prev) => ({ ...prev, savedScreens: prev.savedScreens.filter((s) => s.id !== id) })),
    [persist],
  );

  const addBookmark = useCallback(
    (title: string, href: string) => {
      if (!href.startsWith("/")) return;
      persist((prev) => ({
        ...prev,
        bookmarks: [{ id: String(Date.now()), title: title.trim() || href, href, savedAt: new Date().toISOString() }, ...prev.bookmarks.filter((b) => b.href !== href)].slice(0, 80),
      }));
    },
    [persist],
  );

  const removeBookmark = useCallback(
    (id: string) => persist((prev) => ({ ...prev, bookmarks: prev.bookmarks.filter((b) => b.id !== id) })),
    [persist],
  );

  const setNote = useCallback(
    (geo: string, text: string) => {
      if (!parseGeo(geo)) return;
      persist((prev) => {
        const nextNotes = { ...prev.notes };
        const clean = text.trim();
        if (!clean) delete nextNotes[geo];
        else nextNotes[geo] = { text: clean.slice(0, 4000), updatedAt: new Date().toISOString() };
        return { ...prev, notes: nextNotes };
      });
    },
    [persist],
  );

  const updatePreferences = useCallback(
    (patch: Partial<WorkspacePreferences>) => {
      persist((prev) => ({ ...prev, preferences: { ...prev.preferences, ...patch } }));
    },
    [persist],
  );

  const importWorkspace = useCallback(
    (jsonText: string): { ok: true } | { ok: false; error: string } => {
      const parsed = parseWorkspaceJson(jsonText);
      if (!parsed.ok) return parsed;
      persist(() => parsed.state);
      return { ok: true };
    },
    [persist],
  );

  const clearWorkspace = useCallback(() => {
    persist(() => INITIAL_WORKSPACE);
  }, [persist]);

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      state,
      isWatched,
      toggleWatchlist,
      recordRecent,
      saveComparison,
      deleteComparison,
      saveScreen,
      deleteScreen,
      addBookmark,
      removeBookmark,
      setNote,
      updatePreferences,
      importWorkspace,
      clearWorkspace,
    }),
    [
      state,
      isWatched,
      toggleWatchlist,
      recordRecent,
      saveComparison,
      deleteComparison,
      saveScreen,
      deleteScreen,
      addBookmark,
      removeBookmark,
      setNote,
      updatePreferences,
      importWorkspace,
      clearWorkspace,
    ],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export const useWorkspace = () => useContext(WorkspaceContext);
