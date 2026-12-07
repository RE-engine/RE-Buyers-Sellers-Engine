// Client-side CSV export with formula-injection neutralization and snapshot provenance metadata.

const FORMULA_PREFIX = /^[=+\-@\t\r]/;

export function sanitizeCsvCell(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined) return "";
  let s = String(value);
  if (FORMULA_PREFIX.test(s)) s = `'${s}`;
  if (/[",\n\r]/.test(s)) return `"${s.replaceAll('"', '""')}"`;
  return s;
}

export function buildCsv(
  headers: string[],
  rows: (string | number | boolean | null | undefined)[][],
  meta: { snapshotId?: string | null; asOf?: string | null; releaseId?: string | null; disclaimer?: string; attribution?: string[] } = {},
): string {
  const comments: string[] = [];
  if (meta.snapshotId) comments.push(`# snapshot_id: ${meta.snapshotId}`);
  if (meta.asOf) comments.push(`# available_as_of: ${meta.asOf}`);
  if (meta.releaseId) comments.push(`# release_id: ${meta.releaseId}`);
  if (meta.disclaimer) comments.push(`# notice: ${meta.disclaimer}`);
  if (meta.attribution?.length) comments.push(`# attribution: ${meta.attribution.join(" | ")}`);
  const lines = [
    ...comments,
    headers.map(sanitizeCsvCell).join(","),
    ...rows.map((r) => r.map(sanitizeCsvCell).join(",")),
  ];
  return lines.join("\n") + "\n";
}

export function downloadCsv(filename: string, csvContent: string): void {
  if (typeof window === "undefined") return;
  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
