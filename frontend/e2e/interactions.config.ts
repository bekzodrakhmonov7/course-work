import { defineConfig, devices } from "@playwright/test";
import { baseUrl } from "./settings";

/**
 * The walkthrough of NFR-05 (interactions.e2e.ts): one browser, the installed Google Chrome, without the core flows'
 * setup. `npx playwright test -c e2e/interactions.config.ts`, with WIKI_WALK_INPUT.
 */
export default defineConfig({
  testDir: ".",
  testMatch: "interactions.e2e.ts",
  timeout: 0,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: baseUrl(), ignoreHTTPSErrors: true, actionTimeout: 60_000 },
  projects: [{ name: "chrome", use: { ...devices["Desktop Chrome"], channel: "chrome" } }],
});
