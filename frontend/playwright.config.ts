import { defineConfig } from "@playwright/test";

// Runs the journey against the real API serving the built UI (npm run build first). Uses the installed Chrome
// (no browser download); set PW_CHANNEL=chromium after `npx playwright install chromium` on machines without Chrome.
const port = Number(process.env.E2E_PORT ?? 8799);
const baseURL = process.env.E2E_BASE_URL ?? `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  retries: 0,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL, channel: process.env.PW_CHANNEL ?? "chrome", trace: "retain-on-failure", viewport: { width: 1360, height: 900 } },
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: `uv run python -m backend.app.main`,
        cwd: "..",
        // The test server enables the research preview so the gated corporate expansion module can be exercised; the
        // gate itself (403 owner_approval_pending without it) is covered by the backend tests.
        env: { RE_PORT: String(port), RE_RESEARCH_PREVIEW: "1" },
        url: `${baseURL}/api/v1/health`,
        reuseExistingServer: true,
        timeout: 60_000,
      },
});
