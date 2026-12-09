"use client";

import Link from "next/link";
import { buildGeoBreadcrumbs } from "@/lib/geoHierarchy";
import { GEO_TYPE_LABEL } from "@/lib/format";
import { useSelection } from "@/lib/selection";
import type { ExtendedGeoType } from "@/types/api";

export function GeoBreadcrumbs({
  geoType,
  geoId,
  geoName,
  geoVintage,
  metros,
  compact = false,
}: {
  geoType: ExtendedGeoType;
  geoId: string;
  geoName?: string | null;
  geoVintage?: string | null;
  metros?: { cbsa: string; cbsa_title: string }[];
  compact?: boolean;
}) {
  const sel = useSelection();
  const { nodes, warnings } = buildGeoBreadcrumbs(geoType, geoId, geoName, metros);

  return (
    <div className="space-y-1">
      <nav aria-label="Geographic hierarchy" className="flex flex-wrap items-center gap-1 text-xs text-ink-2">
        {nodes.map((node, idx) => {
          const isLast = idx === nodes.length - 1;
          return (
            <span key={`${node.geoType}:${node.geoId}`} className="inline-flex items-center gap-1">
              {idx > 0 && <span aria-hidden="true" className="text-axis">/</span>}
              {isLast ? (
                <span className="font-semibold text-ink">
                  {node.label}
                </span>
              ) : (
                <Link href={sel.href(node.href)} className="text-accent hover:underline">
                  {node.label}
                </Link>
              )}
            </span>
          );
        })}
        <span className="ml-1 rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] text-ink-2">
          {GEO_TYPE_LABEL[geoType] ?? geoType} · {geoId}
          {geoVintage ? ` · ${geoVintage}` : ""}
        </span>
      </nav>
      {!compact && warnings.length > 0 && (
        <p className="text-[11px] text-warn" role="note">
          {warnings.join(" ")}
        </p>
      )}
    </div>
  );
}
