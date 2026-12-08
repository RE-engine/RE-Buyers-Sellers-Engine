import { describe, expect, it } from "vitest";
import { buildCsv, sanitizeCsvCell } from "@/lib/export";
import { CLASS_COLORS } from "@/maps/MarketMap";

describe("export helpers", () => {
  it("neutralizes spreadsheet formula prefixes and escapes quotes", () => {
    expect(sanitizeCsvCell("=CMD()")).toBe("'=CMD()");
    expect(sanitizeCsvCell("+123")).toBe("'+123");
    expect(sanitizeCsvCell("-10")).toBe("'-10");
    expect(sanitizeCsvCell("@SUM(A1)")).toBe("'@SUM(A1)");
    expect(sanitizeCsvCell('Austin, "TX"')).toBe('"Austin, ""TX"""');
    expect(sanitizeCsvCell(null)).toBe("");
  });

  it("includes snapshot provenance comments and headers in exported CSV", () => {
    const csv = buildCsv(
      ["geo_id", "value"],
      [["12420", 450000]],
      { snapshotId: "snap-0123456789abcdef", asOf: "2026-01-01", releaseId: "acs1_2025", disclaimer: "experimental" },
    );
    expect(csv).toContain("# snapshot_id: snap-0123456789abcdef");
    expect(csv).toContain("# available_as_of: 2026-01-01");
    expect(csv).toContain("# release_id: acs1_2025");
    expect(csv).toContain("# notice: experimental");
    expect(csv).toContain("geo_id,value\n12420,450000");
  });

  it("defines 5 distinct choropleth color classes", () => {
    expect(new Set(CLASS_COLORS).size).toBe(5);
  });
});
