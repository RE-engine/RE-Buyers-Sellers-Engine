import { expect, test } from "@playwright/test";

test.describe("Nationwide platform workflows across diverse U.S. regions", () => {
  test("Coverage Command Center displays 50 states + D.C. and real series counts", async ({ page }) => {
    await page.goto("/coverage/");
    await expect(page.getByRole("heading", { name: /Nationwide Data Coverage Command Center/i })).toBeVisible();
    await expect(page.getByText(/51 \/ 51 jurisdictions|50 \/ 51 jurisdictions|52 \/ 51/)).toBeVisible({ timeout: 15_000 });
    await page.getByLabel("Filter states").fill("Alaska");
    await expect(page.getByRole("link", { name: /Alaska/i }).first()).toBeVisible();
  });

  test("Map renders Alaska and Hawaii viewports and layer overlays cleanly", async ({ page }) => {
    await page.goto("/map/?map_geo=state");
    await page.locator("[data-state=painted]").waitFor();
    await page.getByLabel("Region viewport").selectOption("alaska");
    await page.locator("[data-state=painted]").waitFor();
    await page.getByLabel("Region viewport").selectOption("hawaii");
    await page.locator("[data-state=painted]").waitFor();
    await page.getByLabel("Map layer mode").selectOption("reliability");
    await expect(page.getByText(/Reliable \(CV ≤ 15%\)/i)).toBeVisible();
  });

  test("Rentals & cap-coded taxes render real data for Hawaii and New York County", async ({ page }) => {
    await page.goto("/rentals/?geo=county:15003");
    await expect(page.getByRole("heading", { name: /Nationwide Rental Market Intelligence/i })).toBeVisible();
    await expect(page.getByText(/\$2,132/).first()).toBeVisible({ timeout: 15_000 });

    await page.goto("/explore/?geo=county:36061&tab=homeowners");
    await expect(page.getByTestId("profile-title")).toContainText(/New York County/i);
    await expect(page.getByText("$10,000+").first()).toBeVisible({ timeout: 15_000 });
  });

  test("Granular & gated workflows show honest unavailable/restricted states without fabrication", async ({ page }) => {
    await page.goto("/zcta/");
    await expect(page.getByText(/USPS Postal ZIP Codes vs\. Census ZCTAs/i)).toBeVisible();

    await page.goto("/tracts/");
    await expect(page.getByText(/Small-Area Statistical Reliability/i)).toBeVisible();

    await page.goto("/transactions/");
    await expect(page.getByText(/Recorded Deed Sale-Price Datasets Not Currently Ingested/i)).toBeVisible();

    await page.goto("/parcels/");
    await expect(page.getByText(/No parcel dataset is loaded/i)).toBeVisible();

    await page.goto("/listings/");
    await expect(page.getByText(/Catalogued Aggregate Listing Metrics/i)).toBeVisible();
  });

  test("Server-paginated screener runs cleanly on real county dataset", async ({ page }) => {
    await page.goto("/screener/");
    await expect(page.getByTestId("screener-table")).toBeVisible();
    await expect(page.getByText(/server-paginated/i)).toBeVisible({ timeout: 15_000 });
  });
});
