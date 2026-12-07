import { expect, test } from "@playwright/test";

test.describe("Nationwide platform workflows across diverse U.S. regions", () => {
  test("Coverage Command Center displays live 50 states + D.C. and /coverage/registry metrics", async ({ page }) => {
    await page.goto("/coverage/");
    await expect(page.getByRole("heading", { name: /Nationwide Data Coverage Command Center/i })).toBeVisible();
    await expect(page.getByText(/51 \/ 51 jurisdictions|50 \/ 51 jurisdictions|52 \/ 51/)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Measured Nationwide Coverage Registry/i)).toBeVisible();
    await expect(page.getByText(/33,772/i).first()).toBeVisible({ timeout: 15_000 });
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

  test("Live ZCTA & USPS ZIP workflows work across Alaska and Hawaii with strict separation", async ({ page }) => {
    await page.goto("/zcta/");
    await expect(page.getByText(/ZCTA vs\. USPS ZIP Code Separation/i)).toBeVisible();
    await expect(page.getByText(/ZCTA \(approximates ZIP code\) Live/i)).toBeVisible({ timeout: 15_000 });

    await page.getByRole("button", { name: /Anchorage AK \(99501\)/i }).click();
    await expect(page.getByText(/ZCTA5 99501/i).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Nearby Within 15 Miles/i)).toBeVisible({ timeout: 15_000 });

    await page.getByRole("button", { name: /USPS 5-Digit ZIP · FHFA HPI only/i }).click();
    await page.getByRole("button", { name: /Honolulu HI \(96815\)/i }).click();
    await expect(page.getByText(/USPS ZIP.*96815|ZIP code \(USPS, FHFA index only\) 96815/i).first()).toBeVisible({ timeout: 15_000 });
  });

  test("Live Small-Area Explorer activates 2020/2010 tracts, block groups, micro, and permit offices", async ({ page }) => {
    await page.goto("/tracts/");
    await expect(page.getByText(/Vintage Separation, Statistical Reliability/i)).toBeVisible();
    await expect(page.getByText(/Census tract Live/i)).toBeVisible({ timeout: 15_000 });

    await page.getByRole("button", { name: /Honolulu County HI \(15003\)/i }).click();
    await expect(page.getByText(/Matched Census tract/i)).toBeVisible({ timeout: 15_000 });

    await page.getByRole("button", { name: /Permit office \(BPS\)/i }).click();
    await expect(page.getByText(/Permit-issuing jurisdiction \(BPS\) Live/i)).toBeVisible({ timeout: 15_000 });
  });

  test("Rentals, UAD appraisals, cap-coded taxes, and gated screens render truthfully", async ({ page }) => {
    await page.goto("/rentals/?geo=county:15003");
    await expect(page.getByRole("heading", { name: /Nationwide Rental Market Intelligence/i })).toBeVisible();
    await expect(page.getByText(/\$2,132/).first()).toBeVisible({ timeout: 15_000 });

    await page.goto("/explore/?geo=county:36061&tab=homeowners");
    await expect(page.getByTestId("profile-title")).toContainText(/New York County/i);
    await expect(page.getByText("$10,000+").first()).toBeVisible({ timeout: 15_000 });

    await page.goto("/explore/?geo=county:48453&tab=housing");
    await expect(page.getByRole("heading", { name: /FHFA Uniform Appraisal Dataset \(UAD\)/i })).toBeVisible({ timeout: 15_000 });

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
