import { expect, it } from "vitest";
import { DEFAULT_PREFERENCES, parseWorkspaceJson } from "@/lib/workspace";

it("keeps a valid watch threshold and rejects out-of-range values", () => {
  const ok = parseWorkspaceJson(JSON.stringify({ version: 1, watchlist: [], preferences: { watchThresholdPct: 5 } }));
  expect(ok.ok && ok.state.preferences.watchThresholdPct).toBe(5);
  for (const bad of [-1, 101, "3", null]) {
    const r = parseWorkspaceJson(JSON.stringify({ version: 1, watchlist: [], preferences: { watchThresholdPct: bad } }));
    expect(r.ok && r.state.preferences.watchThresholdPct).toBe(DEFAULT_PREFERENCES.watchThresholdPct);
  }
});
