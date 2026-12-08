"use client";

import { useMemo, useRef, useState, type ReactNode } from "react";

export interface VirtualColumn<T> {
  key: string;
  header: ReactNode;
  className?: string;
  render: (row: T, index: number) => ReactNode;
}

/**
 * Lightweight windowed table for large nationwide datasets (3,200+ counties, 33,000+ ZCTAs, tracts).
 * Renders only visible rows + overscan when row count exceeds `virtualizeThreshold`, keeping DOM nodes bounded.
 */
export function VirtualTable<T>({
  rows,
  columns,
  rowKey,
  caption,
  rowHeight = 36,
  maxHeight = 460,
  overscan = 10,
  virtualizeThreshold = 80,
  empty = "No matching rows.",
  testId,
}: {
  rows: T[];
  columns: VirtualColumn<T>[];
  rowKey: (row: T, index: number) => string;
  caption?: string;
  rowHeight?: number;
  maxHeight?: number;
  overscan?: number;
  virtualizeThreshold?: number;
  empty?: string;
  testId?: string;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [scrollTop, setScrollTop] = useState(0);
  const shouldVirtualize = rows.length > virtualizeThreshold;

  const { start, end, topPad, bottomPad } = useMemo(() => {
    if (!shouldVirtualize) {
      return { start: 0, end: rows.length, topPad: 0, bottomPad: 0 };
    }
    const visibleCount = Math.ceil(maxHeight / rowHeight);
    const s = Math.max(0, Math.floor(scrollTop / rowHeight) - overscan);
    const e = Math.min(rows.length, s + visibleCount + overscan * 2);
    return {
      start: s,
      end: e,
      topPad: s * rowHeight,
      bottomPad: Math.max(0, (rows.length - e) * rowHeight),
    };
  }, [shouldVirtualize, rows.length, maxHeight, rowHeight, scrollTop, overscan]);

  if (rows.length === 0) {
    return <p className="p-4 text-xs text-ink-2">{empty}</p>;
  }

  const slice = rows.slice(start, end);

  return (
    <div
      ref={scrollRef}
      tabIndex={shouldVirtualize ? 0 : undefined}
      role={shouldVirtualize ? "region" : undefined}
      aria-label={shouldVirtualize ? (caption ?? "Data table") : undefined}
      className="overflow-auto"
      style={{ maxHeight: shouldVirtualize ? `${maxHeight}px` : undefined }}
      onScroll={shouldVirtualize ? (e) => setScrollTop(e.currentTarget.scrollTop) : undefined}
      data-testid={testId}
      data-virtualized={shouldVirtualize ? "true" : "false"}
      data-total-rows={rows.length}
    >
      <table className="data">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead className="sticky top-0 z-10">
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={c.className}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {topPad > 0 && (
            <tr aria-hidden="true">
              <td colSpan={columns.length} style={{ height: `${topPad}px`, padding: 0, border: 0 }} />
            </tr>
          )}
          {slice.map((row, idx) => {
            const absIdx = start + idx;
            return (
              <tr key={rowKey(row, absIdx)} style={shouldVirtualize ? { height: `${rowHeight}px` } : undefined}>
                {columns.map((c) => (
                  <td key={c.key} className={c.className}>
                    {c.render(row, absIdx)}
                  </td>
                ))}
              </tr>
            );
          })}
          {bottomPad > 0 && (
            <tr aria-hidden="true">
              <td colSpan={columns.length} style={{ height: `${bottomPad}px`, padding: 0, border: 0 }} />
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
