"use client";

import { createContext, useContext, type ReactNode } from "react";
import { apiUrl, useApi, type ApiError, type Loadable } from "@/services/api";
import { Notice } from "./QualityNotice";
import type { Envelope, MetricDef } from "@/types/api";

const NO_DATA_CODES = new Set(["no_data", "no_common_release", "no_forecasts", "geography_not_found", "no_boundaries", "no_school_crosswalk"]);

/** Loading, error and "no data" states. "No data" (a 404 from a valid query) is not an error and says why. */
export function Async<T>({ state, children, empty }: { state: Loadable<T>; children: (data: T) => ReactNode; empty?: ReactNode }) {
  if (state.loading) {
    return (
      <div role="status" className="loading-state flex items-center gap-2 text-xs text-ink-2">
        <span className="inline-block h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
        <span>Loading market data…</span>
      </div>
    );
  }
  if (state.error) return <ErrorNotice error={state.error} empty={empty} />;
  if (state.data === null) return null;
  return <>{children(state.data)}</>;
}

export function ErrorNotice({ error, empty }: { error: ApiError; empty?: ReactNode }) {
  if (NO_DATA_CODES.has(error.code)) {
    return (
      <Notice kind="info" title="Unavailable">
        {empty ?? error.message}
      </Notice>
    );
  }
  if (error.status === 403) {
    return (
      <Notice kind="warning" title={`Restricted (${error.code})`}>
        {error.message}
      </Notice>
    );
  }
  return (
    <Notice kind="error" title={error.code === "api_unreachable" ? "API not reachable" : `Request failed (${error.code})`}>
      {error.message}
    </Notice>
  );
}

type Catalog = { byCode: Record<string, MetricDef>; list: MetricDef[]; name: (code: string) => string };
const MetricsContext = createContext<Catalog>({ byCode: {}, list: [], name: (c) => c });

export function MetricsProvider({ snapshot, children }: { snapshot: string | null; children: ReactNode }) {
  const { data } = useApi<Envelope<MetricDef[]>>(apiUrl("/metrics", { snapshot_id: snapshot }));
  const list = data?.data ?? [];
  const byCode = Object.fromEntries(list.map((m) => [m.metric_code, m]));
  return <MetricsContext.Provider value={{ byCode, list, name: (c) => byCode[c]?.name ?? c }}>{children}</MetricsContext.Provider>;
}

export const useMetrics = () => useContext(MetricsContext);
