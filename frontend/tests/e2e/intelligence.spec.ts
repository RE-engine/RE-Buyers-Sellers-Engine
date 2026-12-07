import { expect, test } from "@playwright/test";

// Corporate expansion and school district modules against the real snapshot. The test server runs with
// RE_RESEARCH_PREVIEW=1 (playwright.config.ts); without it the expansion API refuses (backend tests cover that).

test("corporate expansion is labeled research-only, association-only and unreviewed", async ({ page }) => {
  await page.goto("/expansion/");
  await expect(page.getByRole("heading", { level: 1, name: /Corporate Expansion/ })).toBeVisible();
  await expect(page.getByText("Research-only · Owner gates D1–D5 open")).toBeVisible();
  await expect(page.getByRole("note").filter({ hasText: "association" }).first()).toBeVisible();
  const summary = page.getByRole("region", { name: "Register summary" });
  await expect(summary).toContainText("Recorded events");
  await expect(summary).toContainText(/\d+ primary release/);
  await expect(summary).toContainText(/\d+ HTTP 200/);
  const register = page.getByRole("region", { name: "Curated event register" });
  await expect(register.getByRole("heading", { name: "Draft announcement register (unreviewed)" })).toBeVisible();
  await expect(register.getByRole("columnheader", { name: "Evidence" })).toBeVisible();
  await expect(register.getByText("Specific release").first()).toBeVisible();
  await expect(register.getByText("News index only")).toHaveCount(0);
  await expect(register).toContainText("Company-announced, unverified");
});

test("expansion event study runs on the real FHFA panel and states it is not causal", async ({ page }) => {
  await page.goto("/expansion/");
  const study = page.getByRole("region", { name: "Event study" });
  await expect(study.getByRole("img").first()).toBeVisible({ timeout: 30_000 });
  await expect(study).toContainText(/p-value|p =|placebo/i);
  await expect(study).toContainText(/Cluster p=/);
  await expect(study).toContainText(/Blocked control pairs:/);
});

test("expansion register filters and opens an event's milestones", async ({ page }) => {
  await page.goto("/expansion/");
  const register = page.getByRole("region", { name: "Curated event register" });
  const rows = register.getByRole("row");
  await expect(rows.nth(1)).toBeVisible();
  await register.getByLabel("Filter by status").selectOption("cancelled");
  await expect(register.getByRole("cell").filter({ hasText: /^cancelled$/ }).first()).toBeVisible();
  await expect(register.getByRole("cell").filter({ hasText: /^operational$/ })).toHaveCount(0);
  await register.getByRole("button").first().click();
  const details = page.getByRole("complementary", { name: "Selected event details" });
  await expect(details).toContainText(/Announced \((day|month)\):/);
  await expect(details).toContainText("Jobs announced*:");
  await expect(details).toContainText("Jobs realized:");
  await expect(details).toContainText("Canceled:");

  // Verify closure filtering exposes audited Bay City closure event separately from expansions
  await register.getByLabel("Filter by status").selectOption("");
  await register.getByLabel("Filter by type").selectOption("closure");
  await expect(register.getByRole("button", { name: "SK Siltron CSS" })).toBeVisible();
});

test("an expansion as-of date hides later announcements", async ({ page }) => {
  await page.goto("/expansion/?as_of=2018-01-01");
  const register = page.getByRole("region", { name: "Curated event register" });
  await expect(register.getByRole("row").nth(1)).toBeVisible();
  const dates = await register.locator("td.tabular").allInnerTexts();
  expect(dates.length).toBeGreaterThan(0);
  for (const d of dates) expect(d <= "2018-01-01").toBe(true);
});

test("school districts rank real Texas districts and never claim a flag that was not assessed", async ({ page }) => {
  await page.goto("/school-districts/");
  await expect(page.getByRole("heading", { level: 1, name: /School District/ })).toBeVisible();
  const tabs = page.getByRole("tablist", { name: "School district sections" });
  await expect(tabs.getByRole("tab")).toHaveCount(3);  // no home-value "premium" study: outside the approved spec
  await expect(tabs).not.toContainText(/Differential|Premium/i);
  const statusStrip = page.getByRole("region", { name: "Coverage and source status" });
  await expect(statusStrip).toContainText(/SABS 2013-2014, 2015-2016 archival only/);
  const rankings = page.getByRole("region", { name: "District rankings" });
  await expect(rankings.getByRole("row").nth(1)).toBeVisible();
  await expect(rankings.getByText("Not assessed").first()).toBeVisible();
  // Descriptors only: no column is a rating, a test score or an admission figure.
  await expect(rankings.getByRole("columnheader")).not.toContainText([/rating|score|admission/i]);
  await expect(rankings).toContainText("test scores and ratings are deferred");
});

test("school district detail and market tabs explain what awaits owner approval", async ({ page }) => {
  await page.goto("/school-districts/");
  await page.getByRole("tab", { name: /Districts in Market/ }).click();
  const market = page.getByRole("region", { name: "Districts in market" });
  await market.getByRole("combobox").first().fill("Austin");
  await page.getByRole("option").first().click();
  await expect(market).toContainText("await owner decision P2 D1");
  await page.getByRole("tab", { name: /Mobility Rankings/ }).click();
  const statusStrip = page.getByRole("region", { name: "Coverage and source status" });
  await expect(statusStrip).toContainText(/SABS 2013-2014, 2015-2016 archival only/);
  const rankings = page.getByRole("region", { name: "District rankings" });
  await rankings.getByRole("button").first().click();
  const detail = page.getByRole("region", { name: "District detail" });
  await expect(detail).toContainText("Not assessed");
  await expect(detail.getByRole("heading", { level: 2 })).toBeVisible();
});

test("school district API refuses the home-value differential study", async ({ request }) => {
  const r = await request.get("/api/v1/intelligence/school-districts/premium-analysis");
  expect(r.status()).toBe(403);
  expect((await r.json()).error.code).toBe("out_of_approved_scope");
});
