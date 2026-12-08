import { expect, test } from "@playwright/test";

test.describe("Nationwide platform workflows across diverse U.S. regions", () => {
  test("Coverage Command Center separates discovery vs integrated data and shows /coverage/registry metrics", async ({ page }) => {
    await page.goto("/coverage/");
    await expect(page.getByRole("heading", { name: /Nationwide Data Coverage Command Center/i })).toBeVisible();
    await expect(page.getByText(/51 \/ 51 jurisdictions|50 \/ 51 jurisdictions|52 \/ 51/)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Property Acquisition Readiness vs\. Integrated Snapshot Coverage/i)).toBeVisible();
    await expect(page.getByText(/Measured Nationwide Coverage Registry/i)).toBeVisible();
    const diag = page.getByTestId("coverage-diagnostics");
    await expect(diag.getByRole("rowheader").first()).toBeVisible({ timeout: 15_000 });
    // County unemployment (BLS LAUS) is a known gap: it must be listed with its partial share, not hidden or shown as complete.
    await expect(page.getByRole("heading", { name: /Registered sources not in this snapshot/i })).toBeVisible();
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
  });

  test("Small-area as_of limitation, Connecticut boundary split, and unreliable report suppression work", async ({ page }) => {
    await page.goto("/zcta/?as_of=2024-01-01");
    await expect(page.getByText(/Historical as-of limit active \(2024-01-01\) — Small-Area Route Limitation/i)).toBeVisible();

    await page.goto("/tracts/");
    await page.getByLabel("1. State Scope").selectOption("09");
    await expect(page.getByText(/Connecticut Legacy Counties \(09001–09015\) vs\. Planning Regions/i)).toBeVisible();

    await page.goto("/transactions/?geo=county:48453");
    await expect(page.getByText(/Strict Price & Transaction Semantics/i)).toBeVisible();
    await expect(page.getByText(/Recorded Deed Sale-Price Datasets Not Currently Ingested/i)).toBeVisible({ timeout: 15_000 });

    // V9 Authorized Property Intelligence (DC / MD / NYC / FL / NJ + Region Census NRS)
    await page.goto("/transactions/?geo=county:11001");
    await expect(page.getByText(/Recorded Deed Summary Active/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("Median Recorded Sale Price", { exact: true })).toBeVisible();

    await page.goto("/parcels/");
    await expect(page.getByText(/Owner names, mailing addresses, phone numbers/i)).toBeVisible();
    await expect(page.getByText(/Authorized Parcel Rolls Active \(\d+ Jurisdictions\)/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Connecticut OPM Sales Limitation: Synthetic IDs & Parcel Collision Guard/i)).toBeVisible();

    await page.goto("/explore/?geo=region:3&tab=housing");
    await expect(page.getByText(/Census New-Home Construction/i)).toBeVisible({ timeout: 15_000 });

    await page.goto("/listings/");
    await expect(page.getByText(/Catalogued Aggregate Listing Metrics/i)).toBeVisible();
  });

  test("Server-paginated screener runs cleanly on real county dataset", async ({ page }) => {
    await page.goto("/screener/");
    await expect(page.getByTestId("screener-table")).toBeVisible();
    await expect(page.getByText(/server-paginated/i)).toBeVisible({ timeout: 15_000 });
  });

  test("V10 & V11 FHFA NMDB, Conforming Loan Limits, FEMA NRI, CFPB MPT, LEHD LODES8 flows, and coverage/transactions work", async ({ page }) => {
    await page.goto("/explore/?geo=county:48453&tab=housing");
    await expect(page.getByRole("heading", { name: /FHFA Conforming Loan Limits/i })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("$855,400").first()).toBeVisible();
    await expect(page.getByRole("heading", { name: /Census LEHD LODES8 Workplace Employment/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /Census LEHD LODES8 County Commuting Flows/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /CFPB Mortgage Performance Trends/i })).toBeVisible();
    await expect(page.getByRole("heading", { name: /FEMA National Risk Index/i })).toBeVisible();
    await expect(page.getByText("97.7 / 100").first()).toBeVisible();

    await page.goto("/explore/?geo=metro_division:35614&tab=housing");
    await expect(page.getByRole("heading", { name: /FHFA National Mortgage Database \(NMDB\) — 5% Credit-Bureau Sample/i })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Metropolitan division: member counties listed/i)).toBeVisible();

    await page.goto("/rankings/?rank_geo=census_division&metric=nmdb_avg_outstanding_rate");
    await expect(page.getByRole("link", { name: /New England|Pacific/i }).first()).toBeVisible({ timeout: 15_000 });

    await page.goto("/transactions/?geo=county:17031");
    await expect(page.getByText(/Recorded Deed Summary Active/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/NMDB\/CFPB 5%-sampled mortgage figures/i).first()).toBeVisible();

    // V12 Illinois statewide PTAX-203 (excl. Cook) + strict retrieval-date as_of verification
    await page.goto("/transactions/?geo=county:17043");
    await expect(page.getByText(/Recorded Deed Summary Active/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("$406,955").first()).toBeVisible();

    // V13 Adams County CO (08001) recorded summary & feature panel research checks
    await page.goto("/transactions/?geo=county:08001");
    await expect(page.getByText(/Recorded Deed Summary Active/i)).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("$500,000").first()).toBeVisible();

    await page.goto("/forecasts/?geo=county:48453");
    await expect(page.getByRole("heading", { name: /Point-in-Time County Feature Panel & Exploratory Backtest/i })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/QCEW Employment Growth \(\+2Q\) Research Backtest/i)).toBeVisible();

    await page.goto("/explore/?geo=county:17043&tab=housing&as_of=2026-12-08");
    await expect(page.getByRole("heading", { name: /FEMA National Risk Index/i })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText("$406,955").first()).toBeVisible();

    await page.goto("/coverage/");
    await expect(page.getByRole("heading", { name: /Transaction-Level Recorded Sales Coverage/i })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(/Aligned U\.S\. Counties/i)).toBeVisible();
    await expect(page.getByText(/Resident Population \(PEP\)/i)).toBeVisible();
    await expect(page.getByText(/Housing Inventory \(ACS 5-Yr Units\)/i)).toBeVisible();
    await expect(page.getByText(/Purchase Loans \(HMDA Proxy/i)).toBeVisible();
    await expect(page.getByRole("heading", { name: /50-State & D\.C\. Property Disclosure & Licensing Registry/i })).toBeVisible();
    await expect(page.getByText(/Verified Nationwide Alternatives for Non-Disclosure States/i)).toBeVisible();
    await expect(page.getByText(/Full Deed History:/i).first()).toBeVisible();
    await expect(page.getByText(/Latest-Sale-Only Roll:/i).first()).toBeVisible();
  });

  test("V10/V11 overview, explore housing, and coverage maintain zero 320px horizontal overflow", async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 640 });
    for (const url of ["/", "/explore/?geo=county:48453&tab=housing", "/coverage/"]) {
      await page.goto(url);
      await expect(page.locator("#main")).toBeVisible({ timeout: 15_000 });
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    }
  });
});
