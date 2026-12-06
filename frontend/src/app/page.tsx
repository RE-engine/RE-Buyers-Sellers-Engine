"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Async } from "@/components/Async";
import { GeoSearch } from "@/components/GeoSearch";
import { Notice } from "@/components/QualityNotice";
import { formatDate, sourceName } from "@/lib/format";
import { summarizeReleases } from "@/lib/releases";
import { useSelection } from "@/lib/selection";
import { apiUrl, useApi } from "@/services/api";
import type { Coverage, Envelope, Health, Release } from "@/types/api";

const START = [
  ["metro:12420", "Austin metro"],
  ["county:48453", "Travis County, TX"],
  ["state:48", "Texas"],
  ["nation:1", "United States"],
] as const;

export default function OverviewPage() {
  const sel = useSelection();
  const router = useRouter();
  const health = useApi<Health>(apiUrl("/health"));
  const sid = sel.snapshot ?? health.data?.current_snapshot ?? null;
  const rels = useApi<{ data: Release[] }>(sid ? apiUrl(`/snapshots/${sid}/releases`) : null);
  const hmdaCounties = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: "hmda_purchase_originations", geo_type: "county", snapshot_id: sel.snapshot }));
  const hmdaMetros = useApi<Envelope<Coverage>>(apiUrl("/coverage", { metric: "hmda_purchase_originations", geo_type: "metro", snapshot_id: sel.snapshot }));
  const hmdaCount = (c: Envelope<Coverage> | null) => Math.max(0, ...(c?.data.releases ?? []).map((r) => r.available));

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <h1 className="text-2xl font-semibold">Who buys, who owns, who moves</h1>
        <p className="max-w-3xl text-sm text-ink-2">
          Aggregate buyer, homeowner, housing and migration statistics for U.S. states, metros, counties and school districts, from free public
          sources. Every value carries its source, release, margin of error and caveats.
        </p>
        <GeoSearch snapshot={sel.snapshot} onSelect={(h) => router.push(sel.href("/explore/", { geo: `${h.geo_type}:${h.geo_id}` }))} />
        <p className="flex flex-wrap gap-2 text-sm">
          <span className="text-ink-2">Start with:</span>
          {START.map(([g, label]) => (
            <Link key={g} href={sel.href("/explore/", { geo: g })} className="text-accent underline">
              {label}
            </Link>
          ))}
        </p>
      </section>

      {health.data && health.data.data_status !== "ready" && (
        <Notice kind="error" title={`Data status: ${health.data.data_status}`}>
          {health.data.data_status === "no_snapshot"
            ? "No data snapshot yet. Run `uv run python scripts/ingest.py` then `uv run python -m pipelines.build`."
            : health.data.data_status === "not_built"
              ? "The current snapshot is not built. Run `uv run python -m pipelines.build`."
              : `The processed snapshot could not be read (${health.data.detail ?? "unknown error"}).`}
        </Notice>
      )}
      {health.error && <Notice kind="error" title="API not reachable">{health.error.message}</Notice>}

      <section aria-labelledby="dates">
        <h2 id="dates" className="mb-2 text-base font-semibold">
          Data dates
        </h2>
        <Async state={rels}>
          {(d) => (
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-testid="data-dates">
              {summarizeReleases(d.data).map((s) => (
                <li key={s.source} className="rounded-lg border border-line bg-surface p-3">
                  <p className="text-sm font-semibold">{sourceName(s.source)}</p>
                  <p className="text-sm">Latest release available {formatDate(s.latestAvailable)}</p>
                  <p className="text-xs text-ink-2">
                    {s.releases} releases · retrieved {formatDate(s.latestRetrieved)}
                    {s.unknownDates ? ` · ${s.unknownDates} with unknown publication date` : ""}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Async>
      </section>

      <section aria-labelledby="coverage">
        <h2 id="coverage" className="mb-2 text-base font-semibold">
          Coverage to know about
        </h2>
        <div className="grid gap-3 lg:grid-cols-2">
          <Notice kind="warning" title="Mortgage (HMDA) coverage is a sample">
            Purchase-loan aggregates exist for {hmdaCount(hmdaCounties.data)} counties and {hmdaCount(hmdaMetros.data)} metros. Elsewhere HMDA
            values are not extracted (not zero). National extraction awaits an owner decision.
          </Notice>
          <Notice kind="info" title="ACS 1-year vs 5-year">
            ACS 1-year covers areas of 65,000+ people; smaller counties and districts use 5-year estimates. The two are never mixed in one
            comparison or line.
          </Notice>
          <Notice kind="info" title="Migration universes">
            IRS migration counts tax filers, Population Estimates count residents, and ACS measures movers. They are shown side by side, not combined.
          </Notice>
          <Notice kind="experimental" title="Forecasts">
            Population growth and property-value change (1–3 quarters, under 12 months) are experimental. None is approved for decisions.{" "}
            <Link className="text-accent underline" href={sel.href("/forecasts/")}>
              See validation
            </Link>
            .
          </Notice>
        </div>
      </section>
    </div>
  );
}
