import { defineConfig, devices } from "@playwright/test";

// Real-browser tests of the dashboard (`npm run e2e`). The global setup builds the SPA into
// .e2e-dist; each test serves it by request interception on https://dashboard.example with a
// stateful fake API (e2e/fakeApi.ts), so no server, port or network is involved.
// @playwright/test is pinned to 1.61.1: its browsers.json wants chromium revision 1228, the
// browser already cached in ~/.cache/ms-playwright, so nothing is downloaded.
export default defineConfig({
  testDir: "./e2e",
  testMatch: "**/*.e2e.ts", // not *.test.* / *.spec.*, so vitest never collects these
  globalSetup: "./e2e/global-setup.ts",
  outputDir: "./test-results",
  fullyParallel: true,
  workers: 3,
  retries: 0,
  reporter: [["list"]],
  timeout: 30_000,
  expect: { timeout: 5_000 },
  use: {
    trace: "off",
    screenshot: "only-on-failure",
    locale: "en-GB",
    timezoneId: "Europe/London",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } }, grepInvert: /@phone/ },
    { name: "phone", use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 } }, grep: /@phone/ },
  ],
});
