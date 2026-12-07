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

function MortgageCoverage({ snapshot }: { snapshot: string }) {
  const params = { metric: "hmda_purchase_originations", snapshot_id: snapshot };
  const counties = useApi<Envelope<Coverage>>(apiUrl("/coverage", { ...params, geo_type: "county" }));
  const metros = useApi<Envelope<Coverage>>(apiUrl("/coverage", { ...params, geo_type: "metro" }));

  return (
    <Notice title="Mortgage (HMDA) coverage">
      <Async state={counties}>
        {({ data: county }) => (
          <Async state={metros}>
            {({ data: metro }) => {
              const countyCounts = new Map(county.releases.map((r) => [r.release_id, r.available]));
              const metroCounts = new Map(metro.releases.map((r) => [r.release_id, r.available]));
              const releases = Array.from(new Set([...countyCounts.keys(), ...metroCounts.keys()])).sort().reverse();
              if (!releases.length) return <p>This snapshot contains no purchase-loan aggregates.</p>;

              return (
                <>
                  <div className="overflow-x-auto">
                    <table className="data">
                      <caption className="text-left">Markets with published purchase-loan counts</caption>
                      <thead>
                        <tr><th scope="col">Release</th><th scope="col" className="num">Counties</th><th scope="col" className="num">Metros</th></tr>
                      </thead>
                      <tbody>
                        {releases.map((release) => (
                          <tr key={release}>
                            <th scope="row" className="wrap-anywhere">{release}</th>
                            <td className="num">{(countyCounts.get(release) ?? 0).toLocaleString()}</td>
                            <td className="num">{(metroCounts.get(release) ?? 0).toLocaleString()}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="mt-2">Coverage varies by release. A missing market has no published count in that release. Cash purchases are outside HMDA coverage.</p>
                </>
              );
            }}
          </Async>
        )}
      </Async>
    </Notice>
  );
}

export default function OverviewPage() {
  const sel = useSelection();
  const router = useRouter();
  const health = useApi<Health>(apiUrl("/health"));
  const sid = sel.snapshot ?? health.data?.current_snapshot ?? null;
  const rels = useApi<{ data: Release[] }>(sid ? apiUrl(`/snapshots/${sid}/releases`) : null);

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
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {(sel.snapshot || health.data?.data_status === "ready") && sid && <MortgageCoverage snapshot={sid} />}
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
