import { defineConfig, devices } from "@playwright/test";
import { baseUrl } from "./settings";

/**
 * The display test of the injection suite (display.e2e.ts), run by the evaluation's harness: one browser, the
 * installed Google Chrome, without the core flows' setup. `npx playwright test -c e2e/display.config.ts`.
 */
export default defineConfig({
  testDir: ".",
  testMatch: "display.e2e.ts",
  timeout: 0,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: baseUrl(), ignoreHTTPSErrors: true },
  projects: [{ name: "chrome", use: { ...devices["Desktop Chrome"], channel: "chrome" } }],
});
