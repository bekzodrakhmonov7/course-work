import { defineConfig, devices } from "@playwright/test";
import { baseUrl } from "./settings";

/**
 * The fault test of NFR-04 (fault.e2e.ts), run by evaluation/verification/nfr04_faults.py: one browser, the
 * installed Google Chrome, without the core flows' setup. `npx playwright test -c e2e/fault.config.ts`.
 */
export default defineConfig({
  testDir: ".",
  testMatch: "fault.e2e.ts",
  timeout: 0,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: baseUrl(), ignoreHTTPSErrors: true, actionTimeout: 60_000 },
  projects: [{ name: "chrome", use: { ...devices["Desktop Chrome"], channel: "chrome" } }],
});
