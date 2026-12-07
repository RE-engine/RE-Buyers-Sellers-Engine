import type { Release } from "@/types/api";

/** Releases grouped by source: count, latest publication, latest availability and latest retrieval. */
export function summarizeReleases(rels: Release[]) {
  const by = new Map<string, Release[]>();
  for (const r of rels) by.set(r.source_id, [...(by.get(r.source_id) ?? []), r]);
  return [...by.entries()]
    .map(([source, rs]) => ({
      source,
      releases: rs.length,
      latestPublished: rs.map((r) => r.published_at).filter((d): d is string => !!d).sort().at(-1) ?? null,
      // available_from is the publication date or, failing that, the server's Last-Modified date (decision 0002).
      latestAvailable: rs.map((r) => r.available_from).filter((d): d is string => !!d).sort().at(-1) ?? null,
      latestRetrieved: rs.map((r) => r.retrieved_at).sort().at(-1) ?? null,
      unknownDates: rs.filter((r) => !r.available_from).length,
    }))
    .sort((a, b) => a.source.localeCompare(b.source));
}
