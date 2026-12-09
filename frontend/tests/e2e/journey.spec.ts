import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

// PRD §27 journey against the real local API and processed snapshot: select a market, inspect characteristics and
// trends, compare three markets, view the map and forecasts, and export a source-attributed CSV.
test.describe.configure({ mode: "serial" });

test.beforeEach(async ({ page }) => {
  page.on("pageerror", (e) => {
    throw e;
  });
});

test("select a market and inspect its profile and trends", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("data-dates")).toContainText("Census ACS");
  // Selecting a market updates the overview in place; the full profile is one link away.
  const search = page.getByRole("combobox", { name: "Select a market" });
  await search.fill("Austin-Round");
  await expect(page.getByRole("option").first()).toContainText("Austin");
  await search.press("Enter");
  await expect(page).toHaveURL(/\?geo=metro(:|%3A)12420/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Austin");
  await page.getByRole("link", { name: "Full profile" }).click();
  await expect(page).toHaveURL(/explore\/\?geo=metro(:|%3A)12420/);
  await expect(page.getByTestId("profile-title")).toHaveText("Austin-Round Rock-San Marcos, TX");
  await expect(page.getByTestId("selected-market")).toContainText("Austin-Round Rock-San Marcos");
  await expect(page.getByRole("article", { name: "Median home value (owner-reported)" })).toContainText("$");

  // Keyboard navigation between tabs.
  await page.getByRole("tab", { name: "Overview" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Buyers" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("region", { name: "Purchase-loan applicants by age" })).toBeVisible();

  await page.getByRole("tab", { name: "Housing" }).click();
  const labor = page.getByRole("region", { name: "Labor market" });
  await expect(labor.getByRole("article", { name: "Unemployment rate (BLS LAUS), latest month" })).toContainText("%");

  await page.getByRole("tab", { name: "Migration" }).click();
  await expect(page.getByText("IRS filer migration")).toBeVisible();

  await page.getByRole("tab", { name: "Trends" }).click();
  await page.getByLabel("Measure").selectOption("fhfa_hpi_po_sa|quarterly");
  await expect(page.getByRole("img", { name: /FHFA purchase-only house price index: line chart/ })).toBeVisible();
  await page.getByRole("button", { name: "Show table" }).click();
  await expect(page.getByRole("cell", { name: /fhfa/ }).first()).toBeVisible();

  // The as-of date replays an earlier state: ACS 2025 (published Oct 2026) disappears.
  await page.getByRole("tab", { name: "Overview" }).click();
  await page.getByLabel(/Point-in-time cutoff/).fill("2026-01-01");
  await expect(page.getByText("Showing data available on 2026-01-01")).toBeVisible();
  await expect(page.getByRole("article", { name: "Households" })).toContainText("2024");
});

test("a three-market link in the API's repeated geo form compares all three and is normalized to geos", async ({ page }) => {
  // Regression: ?geo=a&geo=b&geo=c used to collapse to the first market, silently dropping the other two.
  await page.goto("/compare/?geo=metro:12420&geo=metro:19100&geo=metro:26420&metric=acs_homeownership_rate");
  await expect(page.getByTestId("comparison-value")).toHaveCount(3);
  await expect(page).toHaveURL(/geos=metro%3A12420%2Cmetro%3A19100%2Cmetro%3A26420/);
  expect(new URL(page.url()).searchParams.getAll("geo")).toEqual(["metro:12420"]);
});

test("compare three markets on one release, and a period change leaves no stale values", async ({ page }) => {
  await page.goto("/compare/?geos=metro:12420,metro:19100,metro:26420&metric=acs_homeownership_rate");
  await expect(page.getByTestId("comparison-release")).toHaveText("acs1_2025");
  await expect(page.getByTestId("comparison-value")).toHaveCount(3);
  await expect(page.getByText(/Statistically different|Not statistically different/).first()).toBeVisible();
  await page.getByLabel(/Point-in-time cutoff/).fill("2026-01-01");
  await expect(page.getByTestId("comparison-release")).toHaveText("acs1_2024");
  await expect(page.getByTestId("comparison-value")).toHaveCount(3);

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Export comparison values (CSV)" }).click(),
  ]);
  const [header, ...rows] = readFileSync((await download.path())!, "utf8").trim().split("\n");
  expect(header).toContain("snapshot_id,attribution,available_as_of");
  expect(rows).toHaveLength(3);
  for (const row of rows) {
    expect(row).toContain(",acs1_2024,acs1,");
    expect(row).toContain("Census Bureau");
    expect(row).toMatch(/,2026-01-01\s*$/);
  }
});

test("map renders local boundaries with a legend and an accessible table", async ({ page }) => {
  await page.goto("/map/?map_geo=state&metric=acs_median_home_value");
  await expect(page.getByTestId("market-map").locator("canvas")).toBeVisible();
  await expect(page.getByRole("region", { name: "Legend" })).toContainText("Unavailable");
  await page.getByText(/Table view/).click();
  await expect(page.getByRole("button", { name: "California" })).toBeVisible();
  await page.getByRole("button", { name: "California" }).click();
  await expect(page.getByTestId("selected-market")).toContainText("California");
});

test("forecasts are labeled experimental with horizons under 12 months for property values", async ({ page }) => {
  await page.goto("/forecasts/?geo=metro:12420");
  await expect(page.getByText("Experimental: Not approved for decisions")).toBeVisible();
  const targets = page.getByTestId("forecast-targets");
  await expect(targets).toContainText("property value change");
  await expect(targets).not.toContainText("4 quarters");
  await expect(page.getByTestId("forecast-table").first()).toBeVisible();
  await expect(page.getByRole("img", { name: /history and forecast: line chart/ }).first()).toBeVisible();
});

test("export a source-attributed CSV for the selected market", async ({ page }) => {
  await page.goto("/explore/?geo=county:48453");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Export CSV" }).click()]);
  const text = readFileSync((await download.path())!, "utf8");
  const [header, ...rows] = text.trim().split("\n");
  expect(header).toContain("snapshot_id,attribution");
  expect(header).toContain("release_id");
  expect(rows.length).toBeGreaterThan(100);
  expect(text).toContain("not endorsed or certified by the Census Bureau");
});

test("mortgage scenario starts from the market's medians and labels itself arithmetic", async ({ page }) => {
  await page.goto("/scenarios/?geo=county:48453");
  await expect(page.getByText("Select a market to start")).toHaveCount(0);
  await page.getByLabel("Interest rate (%)").fill("6.5");
  await page.getByRole("button", { name: "Calculate" }).click();
  const result = page.getByTestId("scenario-result");
  await expect(result.getByRole("region", { name: "Cost burden" })).toContainText("%");
  await expect(result).toContainText("ACS median home value");
  await expect(result).toContainText("Excluded: property tax");
  await expect(page.getByRole("region", { name: "Sensitivity" }).getByRole("cell").first()).toContainText("%");
  await expect(page.getByText("Scenario, not a forecast")).toBeVisible();
  await expect(page).toHaveURL(/rate_pct=6\.5/);
});

test("segments state their separation honestly and peers link back to profiles", async ({ page }) => {
  await page.goto("/segments/?seg_geo=metro");
  await expect(page.getByRole("note").filter({ hasText: "separation:" })).toContainText("Silhouette");
  await expect(page.getByRole("table", { name: "Segment medians" })).toContainText("Median home value");
  await page.getByLabel("Medians over").selectOption("fitted");
  await expect(page.getByRole("table", { name: "Segment medians" })).toContainText("Median of the markets that formed each group");
  await page.goto("/explore/?geo=county:48453&tab=peers");
  const peers = page.getByRole("region", { name: "Similar markets" });
  await expect(peers.getByRole("row")).toHaveCount(11);
  await expect(peers.getByTestId("peer-robustness")).toContainText(/stayed among the most similar \d+% of the time/);
  await expect(peers.getByRole("columnheader", { name: "Robustness" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Feature profile" })).toContainText(/above average|below average|about average/);
  await peers.getByRole("button").first().click();
  await expect(page).toHaveURL(/geo=county(:|%3A)(?!48453)\d{5}/);
});

test("a county whose boundary or code changed says so on its profile", async ({ page }) => {
  await page.goto("/explore/?geo=county:51019");
  const breaks = page.getByTestId("series-breaks");
  await expect(breaks).toContainText("boundary changed under the same code: PEP vintage 2013 and earlier");
  await page.goto("/explore/?geo=county:09110");  // Connecticut planning region, new code in 2022
  await expect(page.getByTestId("series-breaks")).toContainText("first appears in");
  await page.goto("/explore/?geo=county:48453");
  await expect(page.getByTestId("profile-title")).toBeVisible();
  await expect(page.getByTestId("series-breaks")).toHaveCount(0);
});

test("forecasts are withheld for an as-of date before the data they use", async ({ page }) => {
  await page.goto("/forecasts/?geo=metro:12420&as_of=2025-01-01");
  await expect(page.getByText(/none existed on 2025-01-01/).first()).toBeVisible();
  await expect(page.getByTestId("forecast-table")).toHaveCount(0);
});

test("the real-time record says plainly that no forecast has matured yet and when the first one will", async ({ page }) => {
  await page.goto("/forecasts/");
  const rec = page.getByRole("region", { name: "Real-time record" });
  await expect(rec.getByTestId("prospective-empty")).toContainText("No forecast has matured yet");
  await expect(rec.getByTestId("prospective-table")).toContainText("Pending");
  await expect(rec.getByTestId("prospective-table")).toContainText(/\d{4}-\d{2}-\d{2}/);
  await expect(rec.getByTestId("ledger-integrity")).toHaveCount(0);
  // Published models state the significance of their gain over the naive baseline.
  await expect(page.getByTestId("forecast-targets")).toContainText("p-value");
  await expect(page.getByTestId("forecast-targets")).toContainText("< 0.001");
});
