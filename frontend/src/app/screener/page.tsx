"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useMetrics } from "@/components/Async";
import { ReliabilityBadge } from "@/components/MetricCard";
import { Notice, QualityNotice } from "@/components/QualityNotice";
import { ServerDistributionPanel, ServerRelationshipPanel } from "@/components/StatCharts";
import { buildCsv, downloadCsv } from "@/lib/export";
import {
  defaultCategoryForMetric,
  formatGrowth,
  formatMoe,
  formatObservationValue,
  formatValue,
  FREQUENCY_OPTIONS_BY_METRIC,
  GEO_TYPE_LABEL,
  missingReasonText,
  productName,
  reliabilityOf,
} from "@/lib/format";
import { useSelection } from "@/lib/selection";
import {
  DEFAULT_SCREENER_CONFIG,
  type ScreenerConfig,
  type ScreenerRule,
  type ScreenGeoType,
  type ScreenReliabilityMode,
  useWorkspace,
  validateScreenerConfig,
} from "@/lib/workspace";
import type { Boundaries } from "@/maps/MarketMap";
import { apiUrl, getJson, useApi } from "@/services/api";
import type { Envelope, MapData, MapValue, ScreenData } from "@/types/api";

const SCREEN_GEOS: ScreenGeoType[] = ["metro", "county", "state"];
const DISTRIBUTIONS = /_distribution$/;
const MAX_RULES = 5;
const PAGE_SIZE = 50;

const SCREEN_TEMPLATES: { id: string; label: string; config: ScreenerConfig }[] = [
  {
    id: "balanced-affordability",
    label: "Price/Income <= 5.5 · Income >= $65k",
    config: DEFAULT_SCREENER_CONFIG,
  },
  {
    id: "inflow-permits",
    label: "Net IRS Filer Inflow >= 0.5% · Permits >= 500",
    config: {
      geoType: "metro",
      state: null,
      minPop: 100_000,
      includeMissingPop: false,
      reliabilityMode: "exclude_unreliable",
      requireAllPresent: true,
      watchlistOnly: false,
      rules: [
        { id: "t1", metric: "irs_net_migration_rate_filer", category: "", product: null, min: "0.5", max: "" },
        { id: "t2", metric: "bps_units_total", category: "", product: null, min: "500", max: "" },
        { id: "t3", metric: "acs_vacancy_rate", category: "", product: null, min: "", max: "10" },
      ],
      extraColumns: ["acs_median_home_value", "qcew_employment"],
      sortBy: "irs_net_migration_rate_filer",
      sortDir: "desc",
    },
  },
  {
    id: "county-tight-vacancy",
    label: "Counties · Vacancy <= 8% · Pop >= 50k (ACS 5y)",
    config: {
      geoType: "county",
      state: null,
      minPop: 50_000,
      includeMissingPop: false,
      reliabilityMode: "exclude_unreliable",
      requireAllPresent: false,
      watchlistOnly: false,
      rules: [
        { id: "c1", metric: "acs_vacancy_rate", category: "", product: "acs5", min: "", max: "8" },
        { id: "c2", metric: "acs_median_household_income", category: "", product: "acs5", min: "70000", max: "" },
      ],
      extraColumns: ["acs_median_home_value", "acs_price_to_income"],
      sortBy: "acs_median_household_income",
      sortDir: "desc",
    },
  },
];

type LoadedLayer = {
  metric: string;
  category: string;
  product: string | null;
  data: MapData | null;
  error: string | null;
  attribution: string[];
  snapshotId: string;
  byGeo: Map<string, MapValue>;
};

function layerKey(metric: string, category: string, product: string | null): string {
  return `${metric}|${category}|${product ?? ""}`;
}

export default function ScreenerPage() {
  const sel = useSelection();
  const metrics = useMetrics();
  const ws = useWorkspace();

  const initialConfig = useMemo(() => {
    const raw = sel.get("cfg");
    if (raw) {
      try {
        return validateScreenerConfig(JSON.parse(raw));
      } catch {
        /* ignore invalid cfg */
      }
    }
    return {
      ...DEFAULT_SCREENER_CONFIG,
      geoType: ws.state.preferences.defaultGeoType,
      minPop: ws.state.preferences.defaultMinPop,
      reliabilityMode: (ws.state.preferences.excludeUnreliableByDefault ? "exclude_unreliable" : "all") as ScreenReliabilityMode,
    };
  }, []); // mount-time seed

  const [config, setConfig] = useState<ScreenerConfig>(initialConfig);
  const [layers, setLayers] = useState<Record<string, LoadedLayer>>({});
  const [loadingLayers, setLoadingLayers] = useState(false);
  const [page, setPage] = useState(0);
  const [selectedGeos, setSelectedGeos] = useState<string[]>([]);
  const [saveLabel, setSaveLabel] = useState("");
  const [copyMsg, setCopyMsg] = useState<string | null>(null);
  const [nameFilter, setNameFilter] = useState("");
  const [extraPicker, setExtraPicker] = useState("qcew_avg_annual_pay");
  const [showViz, setShowViz] = useState(false);
  const [histMetricIdx, setHistMetricIdx] = useState(0);
  const [scatterYIdx, setScatterYIdx] = useState(1);

  // Sync URL cfg when loaded cleanly via bookmark/shareable link
  useEffect(() => {
    const raw = sel.get("cfg");
    if (!raw) return;
    try {
      setConfig(validateScreenerConfig(JSON.parse(raw)));
    } catch {
      /* ignore invalid */
    }
  }, [sel.get("cfg")]);

  const availableMetrics = useMemo(
    () => metrics.list.filter((m) => m.observations > 0 && !DISTRIBUTIONS.test(m.metric_code) && m.status !== "blocked_pending_owner_decision"),
    [metrics.list],
  );

  const bounds = useApi<Boundaries>(apiUrl(`/boundaries/${config.geoType}`, { snapshot_id: sel.snapshot }));
  const stateBounds = useApi<Boundaries>(config.geoType === "county" ? apiUrl("/boundaries/state", { snapshot_id: sel.snapshot }) : null);

  const geoNames = useMemo(() => {
    const m = new Map<string, string>();
    for (const f of bounds.data?.features ?? []) {
      m.set(f.properties.geo_id, f.properties.name);
    }
    return m;
  }, [bounds.data]);

  const stateOptions = useMemo(
    () =>
      [...(stateBounds.data?.features ?? [])]
        .map((f) => ({ id: f.properties.geo_id, name: f.properties.name }))
        .sort((a, b) => a.name.localeCompare(b.name)),
    [stateBounds.data],
  );

  // Deduplicated metric queries required across population, active filter rules, and display columns
  const neededQueries = useMemo(() => {
    const map = new Map<string, { metric: string; category: string; product: string | null }>();
    const popProduct = config.geoType === "county" ? "acs5" : null;
    map.set(layerKey("pep_population", "", null), { metric: "pep_population", category: "", product: null });
    map.set(layerKey("acs_population", "", popProduct), { metric: "acs_population", category: "", product: popProduct });
    for (const r of config.rules) {
      const cat = defaultCategoryForMetric(r.metric, r.category);
      map.set(layerKey(r.metric, cat, r.product), { metric: r.metric, category: cat, product: r.product });
    }
    for (const c of config.extraColumns) {
      const cat = defaultCategoryForMetric(c, null);
      map.set(layerKey(c, cat, null), { metric: c, category: cat, product: null });
    }
    return [...map.entries()];
  }, [config.geoType, config.rules, config.extraColumns]);

  const allColumns = useMemo(() => {
    const seen = new Set<string>();
    const out: { key: string; metric: string; category: string; product: string | null }[] = [];
    for (const r of config.rules) {
      const cat = defaultCategoryForMetric(r.metric, r.category);
      const k = layerKey(r.metric, cat, r.product);
      if (!seen.has(k)) {
        seen.add(k);
        out.push({ key: k, metric: r.metric, category: cat, product: r.product });
      }
    }
    for (const c of config.extraColumns) {
      const cat = defaultCategoryForMetric(c, null);
      const k = layerKey(c, cat, null);
      if (!seen.has(k)) {
        seen.add(k);
        out.push({ key: k, metric: c, category: cat, product: null });
      }
    }
    return out;
  }, [config.rules, config.extraColumns]);

  const serverScreenQuery = useMemo(() => {
    if (config.watchlistOnly || config.reliabilityMode === "reliable_only") return null;
    const filters: string[] = [];
    if (config.minPop > 0) filters.push(`pep_population:gte:${config.minPop}`);
    for (const r of config.rules) {
      const cat = defaultCategoryForMetric(r.metric, r.category);
      const tok = cat ? `${r.metric}@${cat}` : r.metric;
      if (r.min.trim() !== "" && Number.isFinite(Number(r.min))) filters.push(`${tok}:gte:${Number(r.min)}`);
      if (r.max.trim() !== "" && Number.isFinite(Number(r.max))) filters.push(`${tok}:lte:${Number(r.max)}`);
    }
    if (!filters.length || filters.length > 6) return null;
    const cols = allColumns.map((c) => (c.category ? `${c.metric}@${c.category}` : c.metric));
    const sortCol = allColumns.find((c) => c.key === config.sortBy || c.metric === config.sortBy);
    const sortToken = sortCol
      ? `${sortCol.category ? `${sortCol.metric}@${sortCol.category}` : sortCol.metric}:${config.sortDir}`
      : config.minPop > 0
        ? `pep_population:${config.sortDir}`
        : null;
    return {
      geo_type: config.geoType,
      state: config.geoType === "county" ? config.state : null,
      filter: filters,
      column: cols.slice(0, 8),
      sort: sortToken ? [sortToken] : [],
      reliability: config.reliabilityMode === "all" ? "include_all" : "exclude_unreliable",
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
      ...sel.apiParams,
    };
  }, [config, allColumns, page, sel.apiParams]);

  const serverScreen = useApi<Envelope<ScreenData>>(serverScreenQuery ? apiUrl("/screen", serverScreenQuery) : null);
  const needsClientLayers =
    showViz ||
    config.watchlistOnly ||
    config.reliabilityMode === "reliable_only" ||
    config.includeMissingPop ||
    Boolean(nameFilter.trim()) ||
    !serverScreenQuery ||
    Boolean(serverScreen.error);

  useEffect(() => {
    if (!needsClientLayers) {
      setLoadingLayers(false);
      return;
    }
    const ctl = new AbortController();
    setLoadingLayers(true);
    Promise.all(
      neededQueries.map(async ([k, q]): Promise<[string, LoadedLayer]> => {
        try {
          const env = await getJson<Envelope<MapData>>(
            apiUrl(`/map/${config.geoType}`, { metric: q.metric, category: q.category, product: q.product, ...sel.apiParams }),
            ctl.signal,
          );
          return [
            k,
            {
              metric: q.metric,
              category: q.category,
              product: q.product,
              data: env.data,
              error: null,
              attribution: env.attribution,
              snapshotId: env.snapshot_id,
              byGeo: new Map(env.data.values.map((v) => [v.geo_id, v])),
            },
          ];
        } catch (e) {
          const msg = e instanceof Error ? e.message : String(e);
          return [
            k,
            { metric: q.metric, category: q.category, product: q.product, data: null, error: msg, attribution: [], snapshotId: "", byGeo: new Map() },
          ];
        }
      }),
    ).then((entries) => {
      if (!ctl.signal.aborted) {
        setLayers(Object.fromEntries(entries));
        setLoadingLayers(false);
        setPage(0);
      }
    });
    return () => ctl.abort();
  }, [needsClientLayers, config.geoType, sel.snapshot, sel.asOf, neededQueries.map(([k]) => k).join(",")]);

  const pepLayer = layers[layerKey("pep_population", "", null)];
  const acsPopLayer = layers[layerKey("acs_population", "", config.geoType === "county" ? "acs5" : null)];

  const universeIds = useMemo(() => {
    const ids = new Set<string>();
    for (const id of geoNames.keys()) ids.add(id);
    for (const layer of Object.values(layers)) {
      for (const id of layer.byGeo.keys()) ids.add(id);
    }
    return [...ids];
  }, [geoNames, layers]);

  const watchedSet = useMemo(() => new Set(ws.state.watchlist.map((w) => w.geo)), [ws.state.watchlist]);

  const screened = useMemo(() => {
    const q = nameFilter.trim().toLowerCase();
    const out: {
      geoId: string;
      geoKey: string;
      name: string;
      pop: number | null;
      cells: Record<string, MapValue | undefined>;
    }[] = [];

    for (const geoId of universeIds) {
      if (config.geoType === "county" && config.state && !geoId.startsWith(config.state)) continue;
      const gk = `${config.geoType}:${geoId}`;
      if (config.watchlistOnly && !watchedSet.has(gk)) continue;
      const name = geoNames.get(geoId) ?? geoId;
      if (q && !name.toLowerCase().includes(q) && !geoId.includes(q)) continue;

      const popVal = pepLayer?.byGeo.get(geoId)?.value ?? acsPopLayer?.byGeo.get(geoId)?.value ?? null;
      if (config.minPop > 0) {
        if (popVal === null) {
          if (!config.includeMissingPop) continue;
        } else if (popVal < config.minPop) {
          continue;
        }
      }

      let passes = true;
      for (const r of config.rules) {
        const cat = defaultCategoryForMetric(r.metric, r.category);
        const cell = layers[layerKey(r.metric, cat, r.product)]?.byGeo.get(geoId);
        const val = cell?.value ?? null;
        const grade = cell ? (cell.reliability ?? reliabilityOf([], cell.value, cell.moe)) : null;

        if (config.reliabilityMode === "exclude_unreliable" && grade === "unreliable") {
          passes = false;
          break;
        }
        if (config.reliabilityMode === "reliable_only" && val !== null && grade !== null && grade !== "reliable") {
          passes = false;
          break;
        }

        const minNum = r.min.trim() !== "" ? Number(r.min) : null;
        const maxNum = r.max.trim() !== "" ? Number(r.max) : null;
        const hasThreshold = (minNum !== null && Number.isFinite(minNum)) || (maxNum !== null && Number.isFinite(maxNum));

        if (val === null) {
          if (config.requireAllPresent || hasThreshold) {
            passes = false;
            break;
          }
          continue;
        }
        if (minNum !== null && Number.isFinite(minNum) && val < minNum) {
          passes = false;
          break;
        }
        if (maxNum !== null && Number.isFinite(maxNum) && val > maxNum) {
          passes = false;
          break;
        }
      }
      if (!passes) continue;

      const cells: Record<string, MapValue | undefined> = {};
      for (const col of allColumns) {
        cells[col.key] = layers[col.key]?.byGeo.get(geoId);
      }
      out.push({ geoId, geoKey: gk, name, pop: popVal, cells });
    }

    const dir = config.sortDir === "asc" ? 1 : -1;
    out.sort((a, b) => {
      if (config.sortBy === "name") return dir * a.name.localeCompare(b.name);
      if (config.sortBy === "population") {
        if (a.pop === null && b.pop === null) return a.name.localeCompare(b.name);
        if (a.pop === null) return 1;
        if (b.pop === null) return -1;
        return dir * (a.pop - b.pop);
      }
      const col = allColumns.find((c) => c.key === config.sortBy || c.metric === config.sortBy);
      if (!col) return a.name.localeCompare(b.name);
      const va = a.cells[col.key]?.value ?? null;
      const vb = b.cells[col.key]?.value ?? null;
      if (va === null && vb === null) return a.name.localeCompare(b.name);
      if (va === null) return 1;
      if (vb === null) return -1;
      return dir * (va - vb);
    });
    return out;
  }, [universeIds, config, watchedSet, geoNames, nameFilter, pepLayer, acsPopLayer, layers, allColumns]);

  const totalPages = Math.max(1, Math.ceil(screened.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages - 1);
  const pageRows = screened.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE);

  const toggleSort = (colId: string) => {
    setConfig((prev) => ({
      ...prev,
      sortBy: colId,
      sortDir: prev.sortBy === colId && prev.sortDir === "desc" ? "asc" : "desc",
    }));
  };

  const updateRule = (id: string, patch: Partial<ScreenerRule>) => {
    setConfig((prev) => ({
      ...prev,
      rules: prev.rules.map((r) => (r.id === id ? { ...r, ...patch } : r)),
    }));
  };

  const toggleCompareGeo = (gk: string) => {
    setSelectedGeos((prev) => (prev.includes(gk) ? prev.filter((x) => x !== gk) : prev.length >= 5 ? prev : [...prev, gk]));
  };

  const allAttr = useMemo(() => {
    const s = new Set<string>();
    for (const l of Object.values(layers)) for (const a of l.attribution) s.add(a);
    return [...s];
  }, [layers]);

  const usingServerScreen = Boolean(serverScreen.data && !serverScreen.error && !needsClientLayers);

  const serverRows = useMemo(() => {
    if (!usingServerScreen || !serverScreen.data) return null;
    return serverScreen.data.data.rows.map((r) => {
      const cells: Record<string, MapValue | undefined> = {};
      for (const col of allColumns) {
        const tok = col.category ? `${col.metric}@${col.category}` : col.metric;
        const sv = r.values[tok];
        const relMeta = serverScreen.data!.data.releases[tok];
        cells[col.key] = sv
          ? {
              geo_id: r.geo_id,
              geo_vintage: serverScreen.data!.data.config.geo_vintage,
              period_label: relMeta?.period_label ?? "",
              value: sv.value,
              moe: sv.moe,
              unit: metrics.byCode[col.metric]?.unit ?? "",
              missing_reason: null,
              cv: null,
              reliability: sv.reliability,
            }
          : undefined;
      }
      const popSv = r.values["pep_population"];
      return {
        geoId: r.geo_id,
        geoKey: `${config.geoType}:${r.geo_id}`,
        name: r.name ?? r.geo_id,
        pop: popSv?.value ?? null,
        cells,
      };
    });
  }, [usingServerScreen, serverScreen.data, allColumns, config.geoType, metrics.byCode]);

  const effectiveTotalPages = usingServerScreen && serverScreen.data
    ? Math.max(1, Math.ceil(serverScreen.data.data.matched / PAGE_SIZE))
    : totalPages;
  const effectiveSafePage = Math.min(page, effectiveTotalPages - 1);
  const effectiveRows = serverRows ?? pageRows;

  const exportedCsvHref = useMemo(() => {
    if (!usingServerScreen || !serverScreenQuery) return null;
    const { limit: _l, offset: _o, ...rest } = serverScreenQuery;
    return apiUrl("/screen.csv", rest);
  }, [usingServerScreen, serverScreenQuery]);

  const snapId = serverScreen.data?.snapshot_id ?? Object.values(layers).find((l) => l.snapshotId)?.snapshotId ?? sel.snapshot ?? "";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Institutional Multi-Indicator Market Screener</h1>
          <p className="text-xs text-ink-2">
            Cross-sectional screening with numerical thresholds, population floors, CV reliability filters, and reproducible CSV/URL configs.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Link href={sel.href("/workspace/")} className="btn-terminal">
            Saved Screens ({ws.state.savedScreens.length})
          </Link>
          <button
            type="button"
            className="btn-terminal"
            onClick={() => {
              const shareUrl = `${window.location.origin}${sel.href("/screener/", { cfg: JSON.stringify(config) })}`;
              navigator.clipboard?.writeText(shareUrl);
              setCopyMsg("Shareable screener URL copied.");
              setTimeout(() => setCopyMsg(null), 2500);
            }}
          >
            Copy Shareable URL
          </button>
          {exportedCsvHref ? (
            <a href={exportedCsvHref} download className="btn-terminal border-accent bg-accent-soft font-semibold">
              Export CSV ({serverScreen.data!.data.matched})
            </a>
          ) : (
            <button
              type="button"
              className="btn-terminal border-accent bg-accent-soft font-semibold"
              disabled={screened.length === 0}
              onClick={() => {
              const headers = [
                "geo_type",
                "geo_id",
                "name",
                "population",
                ...allColumns.flatMap((c) => [`${c.metric}_value`, `${c.metric}_period`, `${c.metric}_release`, `${c.metric}_reliability`]),
              ];
              const rows = screened.map((r) => [
                config.geoType,
                r.geoId,
                r.name,
                r.pop,
                ...allColumns.flatMap((c) => {
                  const cell = r.cells[c.key];
                  return [
                    cell?.value ?? null,
                    cell?.period_label ?? "",
                    layers[c.key]?.data?.release_id ?? "",
                    cell ? (cell.reliability ?? reliabilityOf([], cell.value, cell.moe) ?? "") : "missing",
                  ];
                }),
              ]);
              const csv = buildCsv(headers, rows, {
                snapshotId: snapId,
                asOf: sel.asOf,
                disclaimer: `multi_indicator_screen geo=${config.geoType} min_pop=${config.minPop} reliability=${config.reliabilityMode}`,
                attribution: allAttr,
              });
              downloadCsv(`market-screen-${config.geoType}-${screened.length}rows.csv`, csv);
            }}
          >
            Export CSV ({screened.length})
          </button>
          )}
        </div>
      </div>

      {copyMsg && (
        <Notice kind="info" title="Link copied">
          {copyMsg}
        </Notice>
      )}

      <Notice kind="info" title="Descriptive threshold screening only">
        Screens filter geographies matching your stated numerical rules on latest single-release observations. Matching a screen is not a price forecast, underwriting approval, or investment recommendation.
      </Notice>

      {/* Preset templates + Workspace saved screens */}
      <section className="panel p-3 space-y-2" aria-label="Screening presets and saved configs">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="font-semibold uppercase tracking-wider text-ink-2">Templates:</span>
            {SCREEN_TEMPLATES.map((tpl) => (
              <button key={tpl.id} type="button" className="btn-terminal py-1" onClick={() => setConfig(tpl.config)}>
                {tpl.label}
              </button>
            ))}
          </div>
          <form
            className="flex items-center gap-1.5"
            onSubmit={(e) => {
              e.preventDefault();
              ws.saveScreen(saveLabel || `${GEO_TYPE_LABEL[config.geoType]} (${config.rules.length} rules)`, config);
              setSaveLabel("");
            }}
          >
            <input
              type="text"
              className="control-input py-1 w-44"
              placeholder="Save preset name…"
              aria-label="Save screening configuration name"
              value={saveLabel}
              onChange={(e) => setSaveLabel(e.target.value)}
            />
            <button type="submit" className="btn-terminal py-1 border-accent bg-accent-soft font-semibold">
              Save Screen
            </button>
          </form>
        </div>
        {ws.state.savedScreens.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 border-t border-line pt-2 text-xs">
            <span className="font-semibold uppercase tracking-wider text-ink-2">Saved:</span>
            {ws.state.savedScreens.map((s) => (
              <span key={s.id} className="inline-flex items-center gap-1 rounded border border-line bg-surface-2 px-2 py-0.5">
                <button type="button" className="text-accent underline" onClick={() => setConfig(s.config)}>
                  {s.label}
                </button>
                <button type="button" className="text-ink-2 hover:text-critical" aria-label={`Delete ${s.label}`} onClick={() => ws.deleteScreen(s.id)}>
                  ×
                </button>
              </span>
            ))}
          </div>
        )}
      </section>

      {/* Geographic Scope, Population & Reliability Controls */}
      <section className="panel p-3 space-y-3" aria-label="Screener universe and reliability controls">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Geography Level
            <select
              className="control-input"
              value={config.geoType}
              onChange={(e) => setConfig((p) => ({ ...p, geoType: e.target.value as ScreenGeoType, state: null }))}
            >
              {SCREEN_GEOS.map((g) => (
                <option key={g} value={g}>
                  {GEO_TYPE_LABEL[g]}
                </option>
              ))}
            </select>
          </label>

          {config.geoType === "county" && (
            <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
              State Scope
              <select
                className="control-input"
                value={config.state ?? ""}
                onChange={(e) => setConfig((p) => ({ ...p, state: e.target.value || null }))}
              >
                <option value="">All U.S. states</option>
                {stateOptions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.id})
                  </option>
                ))}
              </select>
            </label>
          )}

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Minimum Population
            <input
              type="number"
              min="0"
              step="5000"
              className="control-input tabular"
              value={config.minPop}
              onChange={(e) => setConfig((p) => ({ ...p, minPop: Math.max(0, Number(e.target.value) || 0) }))}
            />
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Reliability Gate (ACS CV)
            <select
              className="control-input"
              value={config.reliabilityMode}
              onChange={(e) => setConfig((p) => ({ ...p, reliabilityMode: e.target.value as ScreenReliabilityMode }))}
            >
              <option value="exclude_unreliable">Exclude CV &gt; 30% (Unreliable)</option>
              <option value="reliable_only">Require CV ≤ 15% (Reliable only)</option>
              <option value="all">Include all CV grades</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-semibold uppercase tracking-wider text-ink-2">
            Search Name / GEOID
            <input
              type="search"
              className="control-input"
              placeholder="Filter matched rows…"
              value={nameFilter}
              onChange={(e) => setNameFilter(e.target.value)}
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs text-ink-2">
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={config.requireAllPresent}
              onChange={(e) => setConfig((p) => ({ ...p, requireAllPresent: e.target.checked }))}
            />
            Require all rule indicators non-missing
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={config.includeMissingPop}
              onChange={(e) => setConfig((p) => ({ ...p, includeMissingPop: e.target.checked }))}
            />
            Include markets missing population count
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={config.watchlistOnly}
              onChange={(e) => setConfig((p) => ({ ...p, watchlistOnly: e.target.checked }))}
            />
            Watchlist markets only ({ws.state.watchlist.length})
          </label>
        </div>

        {/* Indicator Filter Rules */}
        <div className="border-t border-line pt-3 space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="panel-title">Numerical Indicator Thresholds ({config.rules.length}/{MAX_RULES})</h2>
            {config.rules.length < MAX_RULES && (
              <button
                type="button"
                className="btn-terminal py-1"
                onClick={() =>
                  setConfig((p) => ({
                    ...p,
                    rules: [...p.rules, { id: `r-${Date.now()}`, metric: "acs_vacancy_rate", category: "", product: null, min: "", max: "" }],
                  }))
                }
              >
                + Add Indicator Rule
              </button>
            )}
          </div>

          <div className="space-y-2">
            {config.rules.map((r, idx) => {
              const freqOpts = FREQUENCY_OPTIONS_BY_METRIC[r.metric];
              const mDef = metrics.byCode[r.metric];
              return (
                <div key={r.id} className="grid gap-2 rounded border border-line bg-surface-2 p-2 sm:grid-cols-12 items-end text-xs min-w-0">
                  <label className="sm:col-span-4 flex flex-col gap-0.5 min-w-0">
                    <span className="text-[10px] font-semibold uppercase text-ink-2">
                      Rule {idx + 1} · Measure {mDef?.unit ? `(${mDef.unit})` : ""}
                    </span>
                    <select
                      className="control-input w-full max-w-full min-w-0"
                      value={r.metric}
                      onChange={(e) => updateRule(r.id, { metric: e.target.value, category: defaultCategoryForMetric(e.target.value, null), product: null })}
                    >
                      {availableMetrics.map((m) => (
                        <option key={m.metric_code} value={m.metric_code}>
                          {m.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="sm:col-span-2 flex flex-col gap-0.5">
                    <span className="text-[10px] font-semibold uppercase text-ink-2">Product / Freq</span>
                    {freqOpts ? (
                      <select
                        className="control-input"
                        value={defaultCategoryForMetric(r.metric, r.category)}
                        onChange={(e) => updateRule(r.id, { category: e.target.value })}
                      >
                        {freqOpts.map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <select
                        className="control-input"
                        value={r.product ?? ""}
                        onChange={(e) => updateRule(r.id, { product: e.target.value || null })}
                      >
                        <option value="">Latest</option>
                        <option value="acs1">ACS 1-year</option>
                        <option value="acs5">ACS 5-year</option>
                      </select>
                    )}
                  </label>
                  <label className="sm:col-span-2 flex flex-col gap-0.5">
                    <span className="text-[10px] font-semibold uppercase text-ink-2">Min (&ge;)</span>
                    <input
                      type="number"
                      step="any"
                      className="control-input tabular"
                      placeholder="Any"
                      value={r.min}
                      onChange={(e) => updateRule(r.id, { min: e.target.value })}
                    />
                  </label>
                  <label className="sm:col-span-2 flex flex-col gap-0.5">
                    <span className="text-[10px] font-semibold uppercase text-ink-2">Max (&le;)</span>
                    <input
                      type="number"
                      step="any"
                      className="control-input tabular"
                      placeholder="Any"
                      value={r.max}
                      onChange={(e) => updateRule(r.id, { max: e.target.value })}
                    />
                  </label>
                  <div className="sm:col-span-2 flex items-center justify-end gap-2">
                    {config.rules.length > 1 && (
                      <button
                        type="button"
                        className="btn-terminal py-1 text-critical"
                        onClick={() => setConfig((p) => ({ ...p, rules: p.rules.filter((x) => x.id !== r.id) }))}
                      >
                        Remove
                      </button>
                    )}
                  </div>
                  {mDef?.caveat && <p className="sm:col-span-12 text-[10px] italic text-ink-2">{mDef.caveat}</p>}
                </div>
              );
            })}
          </div>

          {/* Extra display columns */}
          <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
            <span className="font-semibold text-ink-2">Display columns:</span>
            {config.extraColumns.map((c) => (
              <span key={c} className="inline-flex items-center gap-1 rounded border border-line bg-surface px-2 py-0.5">
                {metrics.name(c)}
                <button
                  type="button"
                  className="text-ink-2 hover:text-critical"
                  aria-label={`Hide column ${c}`}
                  onClick={() => setConfig((p) => ({ ...p, extraColumns: p.extraColumns.filter((x) => x !== c) }))}
                >
                  ×
                </button>
              </span>
            ))}
            {config.extraColumns.length < 4 && (
              <span className="inline-flex flex-wrap items-center gap-1 max-w-full">
                <select aria-label="Additional display column" className="control-input py-1 max-w-[min(20rem,calc(100vw-4rem))] min-w-0" value={extraPicker} onChange={(e) => setExtraPicker(e.target.value)}>
                  {availableMetrics.map((m) => (
                    <option key={m.metric_code} value={m.metric_code}>
                      {m.name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="btn-terminal py-1"
                  onClick={() =>
                    setConfig((p) => (p.extraColumns.includes(extraPicker) ? p : { ...p, extraColumns: [...p.extraColumns, extraPicker] }))
                  }
                >
                  + Column
                </button>
              </span>
            )}
          </div>
        </div>
      </section>

      {/* Compare Batch Action Bar */}
      {selectedGeos.length > 0 && (
        <div className="panel flex flex-wrap items-center justify-between gap-2 p-2.5 text-xs bg-accent-soft border-accent/40">
          <span>
            <strong>{selectedGeos.length}</strong> selected for comparison (max 5):{" "}
            <span className="font-mono text-ink-2">{selectedGeos.join(", ")}</span>
          </span>
          <div className="flex items-center gap-2">
            <button type="button" className="btn-terminal py-1" onClick={() => setSelectedGeos([])}>
              Clear
            </button>
            <Link
              href={sel.href("/compare/", { geos: selectedGeos.join(",") })}
              className={`btn-terminal py-1 border-accent bg-surface font-semibold ${selectedGeos.length < 2 ? "pointer-events-none opacity-50" : ""}`}
            >
              Compare {selectedGeos.length} Markets →
            </Link>
          </div>
        </div>
      )}

      {/* Statistical Visualizations Lab (Distribution, Outliers & Cross-Market Scatter) */}
      <section className="panel p-3 space-y-3" aria-label="Statistical distribution and scatter visualizations">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="panel-title">Distribution, Geographic Outliers &amp; Cross-Market Scatter</h2>
            <p className="text-[11px] text-ink-2">
              Evaluates the {screened.length.toLocaleString()} matched {GEO_TYPE_LABEL[config.geoType].toLowerCase()}s using loaded release layers. Association only.
            </p>
          </div>
          <button type="button" className="btn-terminal py-1" onClick={() => setShowViz((v) => !v)}>
            {showViz ? "Hide charts" : "Show distribution & scatter charts"}
          </button>
        </div>

        {showViz && allColumns.length > 0 && (
          <div className="grid gap-4 lg:grid-cols-2 border-t border-line pt-3">
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-ink">Distribution &amp; IQR Outliers</span>
                <select
                  aria-label="Histogram indicator"
                  className="control-input py-1"
                  value={Math.min(histMetricIdx, allColumns.length - 1)}
                  onChange={(e) => setHistMetricIdx(Number(e.target.value))}
                >
                  {allColumns.map((c, i) => (
                    <option key={c.key} value={i}>
                      {metrics.name(c.metric)}
                    </option>
                  ))}
                </select>
              </div>
              {(() => {
                const col = allColumns[Math.min(histMetricIdx, allColumns.length - 1)];
                const matchedRows = screened
                  .map((r) => r.cells[col.key])
                  .filter((c): c is MapValue => !!c);
                return (
                  <ServerDistributionPanel
                    metric={col.metric}
                    category={col.category}
                    geoType={config.geoType}
                    state={config.geoType === "county" ? config.state : null}
                    reliability={config.reliabilityMode === "all" ? "include_all" : "exclude_unreliable"}
                    label={metrics.name(col.metric)}
                    unit={layers[col.key]?.data?.unit}
                    fallbackRows={matchedRows}
                    names={geoNames}
                  />
                );
              })()}
            </div>

            <div className="space-y-2">
              {allColumns.length >= 2 ? (
                (() => {
                  const cx = allColumns[Math.min(histMetricIdx, allColumns.length - 1)];
                  const cy = allColumns[Math.min(scatterYIdx === histMetricIdx ? (histMetricIdx + 1) % allColumns.length : scatterYIdx, allColumns.length - 1)];
                  const pts = screened
                    .map((r) => {
                      const vx = r.cells[cx.key]?.value;
                      const vy = r.cells[cy.key]?.value;
                      if (vx === null || vx === undefined || vy === null || vy === undefined) return null;
                      return {
                        geoId: r.geoId,
                        name: r.name,
                        x: vx,
                        y: vy,
                        watched: watchedSet.has(r.geoKey),
                        active: sel.geo?.type === config.geoType && sel.geo.id === r.geoId,
                      };
                    })
                    .filter((p): p is NonNullable<typeof p> => p !== null);
                  return (
                    <>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <span className="font-semibold text-ink">Cross-Market Scatter (X vs Y)</span>
                        <select
                          aria-label="Scatter Y indicator"
                          className="control-input py-1 max-w-[min(20rem,calc(100vw-4rem))] min-w-0"
                          value={Math.min(scatterYIdx, allColumns.length - 1)}
                          onChange={(e) => setScatterYIdx(Number(e.target.value))}
                        >
                          {allColumns.map((c, i) => (
                            <option key={c.key} value={i}>
                              Y: {metrics.name(c.metric)}
                            </option>
                          ))}
                        </select>
                      </div>
                      <ServerRelationshipPanel
                        xMetric={cx.metric}
                        xCat={cx.category}
                        yMetric={cy.metric}
                        yCat={cy.category}
                        xLabel={metrics.name(cx.metric)}
                        yLabel={metrics.name(cy.metric)}
                        xUnit={layers[cx.key]?.data?.unit}
                        yUnit={layers[cy.key]?.data?.unit}
                        geoType={config.geoType}
                        state={config.geoType === "county" ? config.state : null}
                        reliability={config.reliabilityMode === "all" ? "include_all" : "exclude_unreliable"}
                        fallbackPoints={pts}
                      />
                    </>
                  );
                })()
              ) : (
                <p className="text-xs text-ink-2">Add at least two rule or display columns to plot cross-market scatter relationships.</p>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Results Table */}
      <section className="panel overflow-hidden" aria-label="Screening results">
        <div className="panel-header">
          <div>
          <span className="panel-title">
            {usingServerScreen
              ? `${serverScreen.data!.data.matched.toLocaleString()} matching ${GEO_TYPE_LABEL[config.geoType].toLowerCase()}s (server-paginated)`
              : loadingLayers
                ? "Evaluating screen across geographies…"
                : `${screened.length.toLocaleString()} matching ${GEO_TYPE_LABEL[config.geoType].toLowerCase()}s`}
          </span>
            <p className="text-[11px] text-ink-2">
              {usingServerScreen ? (
                <>
                  Server screen: <strong>{serverScreen.data!.data.matched.toLocaleString()}</strong> / {serverScreen.data!.data.universe.toLocaleString()} matched
                  {Object.keys(serverScreen.data!.data.excluded).length > 0 && (
                    <> · excluded ({Object.entries(serverScreen.data!.data.excluded).map(([k, v]) => `${k}: ${v}`).join(", ")})</>
                  )}
                </>
              ) : (
                <>Universe evaluated: {universeIds.length.toLocaleString()} geographies</>
              )}{" "}
              · Snapshot <code>{snapId || "latest"}</code>
              {sel.asOf && <> · available as of <code>{sel.asOf}</code></>}
            </p>
          </div>
          <span className="text-xs text-ink-2 tabular">
            Page {effectiveSafePage + 1} of {effectiveTotalPages}
          </span>
        </div>

        {Object.values(layers).some((l) => l.error) && (
          <div className="p-3 border-b border-line bg-warn-soft text-xs text-warn">
            Some selected indicators had no release for {GEO_TYPE_LABEL[config.geoType].toLowerCase()}
            {sel.asOf ? ` as of ${sel.asOf}` : ""}:{" "}
            {Object.values(layers)
              .filter((l) => l.error)
              .map((l) => `${metrics.name(l.metric)} (${l.error})`)
              .join("; ")}
          </div>
        )}

        <div className="overflow-x-auto">
          <table className="data" data-testid="screener-table">
            <thead>
              <tr>
                <th scope="col" className="w-8">Sel</th>
                <th scope="col" className="w-8">★</th>
                <th scope="col">
                  <button type="button" className="font-semibold hover:text-accent" onClick={() => toggleSort("name")}>
                    Geography {config.sortBy === "name" ? (config.sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th scope="col" className="num">
                  <button type="button" className="font-semibold hover:text-accent" onClick={() => toggleSort("population")}>
                    Population {config.sortBy === "population" ? (config.sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                {allColumns.map((c) => {
                  const meta = layers[c.key]?.data;
                  return (
                    <th key={c.key} scope="col" className="num">
                      <button type="button" className="font-semibold hover:text-accent text-right" onClick={() => toggleSort(c.key)}>
                        {metrics.name(c.metric)} {config.sortBy === c.key ? (config.sortDir === "asc" ? "↑" : "↓") : ""}
                      </button>
                      {meta && (
                        <span className="block text-[9px] font-normal normal-case text-ink-2">
                          {productName(meta.product)} · {meta.period_label}
                        </span>
                      )}
                    </th>
                  );
                })}
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {effectiveRows.length === 0 ? (
                <tr>
                  <td colSpan={allColumns.length + 5} className="text-center text-ink-2 py-6">
                    {loadingLayers || serverScreen.loading ? "Loading matching markets…" : "No markets matched all active thresholds. Relax a threshold or population floor."}
                  </td>
                </tr>
              ) : (
                effectiveRows.map((row) => {
                  const watched = watchedSet.has(row.geoKey);
                  const checked = selectedGeos.includes(row.geoKey);
                  return (
                    <tr key={row.geoId}>
                      <td>
                        <input
                          type="checkbox"
                          checked={checked}
                          aria-label={`Select ${row.name} for comparison`}
                          onChange={() => toggleCompareGeo(row.geoKey)}
                        />
                      </td>
                      <td>
                        <button
                          type="button"
                          aria-label={watched ? `Remove ${row.name} from watchlist` : `Add ${row.name} to watchlist`}
                          className={watched ? "text-warn" : "text-ink-2 hover:text-ink"}
                          onClick={() => ws.toggleWatchlist(row.geoKey, row.name)}
                        >
                          <span aria-hidden="true">{watched ? "★" : "☆"}</span>
                        </button>
                      </td>
                      <td>
                        <Link className="font-medium text-accent underline" href={sel.href("/explore/", { geo: row.geoKey })}>
                          {row.name}
                        </Link>
                        <span className="ml-1.5 font-mono text-[10px] text-ink-2">{row.geoId}</span>
                      </td>
                      <td className="num tabular">{row.pop !== null ? row.pop.toLocaleString() : "Unavailable"}</td>
                      {allColumns.map((c) => {
                        const cell = row.cells[c.key];
                        const grade = cell ? (cell.reliability ?? reliabilityOf([], cell.value, cell.moe)) : null;
                        const isGrowth = c.metric.includes("_growth") && cell?.unit === "proportion";
                        return (
                          <td key={c.key} className="num">
                            {!cell || cell.value === null ? (
                              <span className="text-na text-[11px]" title={missingReasonText(cell?.missing_reason)}>
                                Unavailable
                              </span>
                            ) : (
                              <div>
                                <span className="font-semibold tabular">
                                  {isGrowth ? formatGrowth(cell.value) : formatObservationValue(cell.value, cell.unit, undefined, c.metric)}
                                </span>
                                {cell.moe !== null && (
                                  <span className="block text-[10px] text-ink-2 tabular">{formatMoe(cell.moe, cell.unit)}</span>
                                )}
                                {grade && grade !== "reliable" && (
                                  <div className="mt-0.5 flex justify-end">
                                    <ReliabilityBadge grade={grade} />
                                  </div>
                                )}
                              </div>
                            )}
                          </td>
                        );
                      })}
                      <td>
                        <Link className="text-xs text-accent underline" href={sel.href("/forecasts/", { geo: row.geoKey })}>
                          Forecasts
                        </Link>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      <nav aria-label="Screener pagination" className="flex items-center gap-3 text-xs">
        <button type="button" className="btn-terminal" disabled={effectiveSafePage === 0} onClick={() => setPage((p) => Math.max(0, p - 1))}>
          Previous
        </button>
        <span className="tabular text-ink-2">
          Page {effectiveSafePage + 1} of {effectiveTotalPages}
        </span>
        <button type="button" className="btn-terminal" disabled={effectiveSafePage + 1 >= effectiveTotalPages} onClick={() => setPage((p) => p + 1)}>
          Next
        </button>
      </nav>

      {/* Transparent Indicator Definitions & Releases */}
      <details className="panel p-3 text-xs">
        <summary className="cursor-pointer font-semibold text-ink">
          Active Indicator Definitions &amp; Single-Release Coverage ({allColumns.length} layers)
        </summary>
        <div className="mt-2 overflow-x-auto">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Indicator</th>
                <th scope="col">Release</th>
                <th scope="col">Period</th>
                <th scope="col" className="num">Published</th>
                <th scope="col">Caveat</th>
              </tr>
            </thead>
            <tbody>
              {allColumns.map((c) => {
                const l = layers[c.key]?.data;
                const def = metrics.byCode[c.metric];
                return (
                  <tr key={c.key}>
                    <td className="font-medium">{metrics.name(c.metric)}</td>
                    <td><code>{l?.release_id ?? "—"}</code></td>
                    <td>{l?.period_label ?? "—"}</td>
                    <td className="num">{l ? `${l.published} / ${l.published + l.null_values}` : "—"}</td>
                    <td className="text-ink-2">{def?.caveat ?? def?.universe ?? "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </details>

      <QualityNotice attribution={allAttr} snapshotId={snapId || undefined} notes={["Each screened layer uses one common release for the chosen geography type; ACS 1-year is limited to geographies >= 65,000 population."]} />
    </div>
  );
}
