import { expect, test } from "@playwright/test";

// PRD targets: cached dashboard < 2 s, map < 3 s. Run with `bash scripts/benchmark.sh` (E2E_PERF=1); timings depend on
// hardware, so the normal journey run skips this file. Cold = new browser context (empty cache); warm = reload.
test.skip(!process.env.E2E_PERF, "set E2E_PERF=1 (bash scripts/benchmark.sh)");

async function timed(page: import("@playwright/test").Page, url: string, ready: () => Promise<void>) {
  const t = Date.now();
  await page.goto(url);
  await ready();
  return Date.now() - t;
}

test("dashboard and map load times", async ({ browser }) => {
  const rows: [string, number, number, number][] = [];
  const cases: [string, string, number, (p: import("@playwright/test").Page) => Promise<void>][] = [
    ["profile (metro)", "/explore/?geo=metro:12420", 2000, (p) => expect(p.getByRole("article", { name: "Households" })).toBeVisible()],
    ["comparison (3 metros)", "/compare/?geos=metro:12420,metro:19100,metro:26420&metric=acs_homeownership_rate", 2000,
      (p) => expect(p.getByTestId("comparison-value")).toHaveCount(3)],
    ["forecasts (metro)", "/forecasts/?geo=metro:12420", 2000, (p) => expect(p.getByTestId("forecast-table").first()).toBeVisible()],
    ["map (3,222 counties)", "/map/?map_geo=county&metric=acs_median_home_value", 3000,
      (p) => expect(p.locator('[data-testid="market-map"][data-state="painted"]')).toBeVisible()],
  ];
  for (const [name, url, target, ready] of cases) {
    const ctx = await browser.newContext();
    const page = await ctx.newPage();
    const cold = await timed(page, url, () => ready(page));
    const warm = await timed(page, url, () => ready(page));
    rows.push([name, cold, warm, target]);
    await ctx.close();
  }
  console.log("page | cold ms | warm ms | target ms");
  for (const r of rows) console.log(r.join(" | "));
  for (const [name, , warm, target] of rows) expect(warm, `${name} warm load`).toBeLessThan(target);
});
