import { defineConfig, devices } from "@playwright/test";
import { baseUrl } from "./settings";

/**
 * The criteria the core flows' report leaves "by hand" (1.4.11, 2.4.6), measured and listed by script
 * (by-hand.e2e.ts): one browser, the installed Google Chrome. `npx playwright test -c e2e/by-hand.config.ts`, with
 * WIKI_BY_HAND_INPUT.
 */
export default defineConfig({
  testDir: ".",
  testMatch: "by-hand.e2e.ts",
  timeout: 0,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: baseUrl(), ignoreHTTPSErrors: true, actionTimeout: 60_000 },
  projects: [{ name: "chrome", use: { ...devices["Desktop Chrome"], channel: "chrome" } }],
});
