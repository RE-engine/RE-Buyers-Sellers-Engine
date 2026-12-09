import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("overview defaults to the United States with numbered research sections, KPIs and clean numbers", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("selected-market")).toContainText("United States");
  await expect(page.getByTestId("data-dates-summary")).toContainText("Snapshot built");
  for (const name of [
    "Market overview",
    "Primary indicators",
    "Geographic intelligence and historical trends",
    "Buyer demand and migration",
    "Seller pressure and housing supply",
    "Market liquidity and imbalance",
    "Affordability and mortgage rates",
    "Employment and economic risk",
    "Emerging signals and predictive models",
    "Data coverage and methodology",
  ]) {
    await expect(page.getByRole("heading", { level: 2, name: new RegExp(name) })).toBeVisible();
  }
  await expect(page.getByTestId("kpi-grid").getByRole("article", { name: "Median home value" })).toContainText("$");
  const screener = page.getByRole("group", { name: "Metro screen" });
  await screener.getByRole("button", { name: "Lowest price-to-income" }).click();
  await expect(page.getByRole("table", { name: /Metros ranked by/ })).toContainText("2025");
  const text = await page.locator("main").innerText();
  expect(text).not.toMatch(/(^|[^\d])[-+]0\.0+(?!\d)/); // no "-0.0" or "+0.0"
  expect(text).not.toContain("County/metro only");
});

test("map supports state-to-county drill-down and market profile inspector", async ({ page }) => {
  await page.goto("/map/?map_geo=state&metric=acs_median_home_value");
  await expect(page.locator("[data-state=painted]")).toBeVisible();
  await page.getByText(/Table view/).click();
  await page.getByRole("button", { name: "Texas" }).click();
  const inspector = page.getByRole("region", { name: "Selected market inspector" });
  await expect(inspector).toContainText("Texas");
  await inspector.getByRole("button", { name: /Drill down to counties/ }).click();
  await expect(page).toHaveURL(/map_geo=county/);
  await expect(page).toHaveURL(/state=48/);
});

test("compare page renders multi-indicator side-by-side matrix", async ({ page }) => {
  await page.goto("/compare/?geos=metro:12420,metro:19100&metric=acs_homeownership_rate");
  const matrix = page.getByRole("region", { name: "Multi-indicator benchmark matrix" });
  await expect(matrix).toBeVisible();
  await expect(matrix).toContainText("Median home value");
  await expect(matrix).toContainText("Home value to income ratio");
});

test("corporate expansion renders state event distribution and local housing signals", async ({ page }) => {
  await page.goto("/expansion/");
  const geo = page.getByRole("region", { name: "Geographic event distribution" });
  await expect(geo).toBeVisible();
  await expect(geo.getByRole("group", { name: /U\.S\. state map/ })).toBeVisible();
  await geo.getByRole("button", { name: "Show table" }).click();
  await expect(geo.getByRole("table")).toBeVisible();

  const details = page.getByRole("complementary", { name: "Selected event details" });
  await expect(details).toContainText("Local Market Context");
});

test("school district detail shows household mobility and methodological limitations", async ({ page }) => {
  await page.goto("/school-districts/");
  const rankings = page.getByRole("region", { name: "District rankings" });
  await rankings.getByRole("row").nth(1).getByRole("button").click();
  const detail = page.getByRole("region", { name: "District detail" });
  await expect(detail).toContainText("ACS Household Mobility");
  await expect(detail).toContainText("403 out_of_approved_scope");
  await expect(detail).toContainText("Methodological Limitations");
});

test("data registry filters metric definitions and exposes release hashes", async ({ page }) => {
  await page.goto("/data/");
  await page.getByLabel("Search metric definitions").fill("demand_pressure");
  await expect(page.getByText("demand_pressure")).toBeVisible();
  await page.getByText(/Full Release Registry/).click();
  await expect(page.getByRole("link", { name: "Source file" }).first()).toBeVisible();
});

test("a11y and 320px reflow on enriched county drill-down map", async ({ page }) => {
  await page.goto("/map/?map_geo=county&state=48&metric=acs_median_home_value");
  await page.locator("[data-state=painted]").waitFor();
  const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  expect(axe.violations).toEqual([]);

  await page.setViewportSize({ width: 320, height: 800 });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test("buyer and seller tabs show historical series and listing-gate disclosure", async ({ page }) => {
  await page.goto("/explore/?geo=metro:12420&tab=buyers");
  await expect(page.getByRole("region", { name: "Purchasing power summary" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Historical Buyer Activity & Income Indicators" })).toBeVisible();

  await page.getByRole("tab", { name: "Homeowners" }).click();
  await expect(page.getByText(/Owner Decision 18/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Historical Seller, Turnover & Supply Indicators" })).toBeVisible();
});

test("indices page and data freshness monitor degrade cleanly before backend merge", async ({ page }) => {
  await page.goto("/indices/");
  await expect(page.getByRole("heading", { level: 1, name: /Market Indices/ })).toBeVisible();
  await page.goto("/data/");
  await expect(page.getByRole("region", { name: "Automated data freshness monitor" })).toBeVisible();
  await page.goto("/forecasts/");
  await expect(page.getByRole("region", { name: "Evidence classification" })).toBeVisible();
});
