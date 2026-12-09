import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// WCAG 2.1 A and AA rules on every page and profile tab, against the real snapshot.
const PAGES: [string, string, (p: Page) => Promise<void>][] = [
  ["overview", "/", (p) => p.getByTestId("data-dates").waitFor()],
  ...["overview", "buyers", "homeowners", "housing", "migration", "peers", "signals", "trends"].map(
    (t) => [`profile ${t}`, `/explore/?geo=metro:12420&tab=${t}`, (p: Page) => p.getByRole("tabpanel").waitFor()] as [string, string, (p: Page) => Promise<void>],
  ),
  ["profile with geography changes", "/explore/?geo=county:51019", (p) => p.getByTestId("series-breaks").waitFor()],
  ["map", "/map/?map_geo=state", (p) => p.locator("[data-state=painted]").waitFor()],
  ["compare", "/compare/?geos=metro:12420,metro:19100", (p) => p.getByRole("table").first().waitFor()],
  ["rankings", "/rankings/", (p) => p.getByRole("table").first().waitFor()],
  ["indices", "/indices/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["segments", "/segments/", (p) => p.getByRole("table", { name: "Segment medians" }).waitFor()],
  ["forecasts", "/forecasts/?geo=metro:12420", (p) => p.getByTestId("forecast-targets").waitFor()],
  ["scenarios", "/scenarios/?geo=county:48453&rate_pct=6.5", (p) => p.getByTestId("scenario-result").waitFor()],
  ["data", "/data/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["expansion (research preview)", "/expansion/", (p) => p.getByRole("region", { name: "Event study" }).getByRole("img").first().waitFor()],
  ["school districts", "/school-districts/", (p) => p.getByRole("region", { name: "District rankings" }).getByRole("row").nth(1).waitFor()],
  ["screener", "/screener/", (p) => p.getByTestId("screener-table").waitFor()],
  ["workspace", "/workspace/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["reports", "/reports/?geos=metro:12420,county:48453", (p) => p.getByRole("article", { name: "Generated research report" }).waitFor()],
  ["historical replay", "/history/?geo=metro:12420", (p) => p.getByTestId("historical-diff-table").waitFor()],
  ["coverage command center", "/coverage/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["zcta intelligence", "/zcta/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["census tracts", "/tracts/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["property transactions", "/transactions/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["parcel explorer", "/parcels/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["inventory and listings", "/listings/", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
  ["rental intelligence", "/rentals/?geo=county:15003", (p) => p.getByRole("heading", { level: 1 }).waitFor()],
];

for (const [name, url, ready] of PAGES) {
  test(`a11y: ${name}`, async ({ page }) => {
    await page.goto(url);
    await ready(page);
    await page.waitForLoadState("networkidle");
    const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    const found = r.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.length} × ${v.nodes.slice(0, 2).map((n) => n.target.join(" ")).join(" | ")}`);
    expect(found, found.join("\n")).toEqual([]);
  });
}

test("a11y: the scanner catches a planted violation (control)", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(() => {
    const img = document.createElement("img");
    img.src = "/icon.svg";
    document.querySelector("main")!.append(img);
  });
  const r = await new AxeBuilder({ page }).withTags(["wcag2a"]).analyze();
  expect(r.violations.map((v) => v.id)).toContain("image-alt");
});

// WCAG 1.4.10 reflow: at 320 CSS px no page may need horizontal scrolling (wide tables scroll inside their own box).
for (const [name, url, ready] of PAGES.filter(([n]) => !n.startsWith("profile ") || n === "profile overview" || n === "profile peers")) {
  test(`reflow 320px: ${name}`, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 800 });
    await page.goto(url);
    await ready(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}
