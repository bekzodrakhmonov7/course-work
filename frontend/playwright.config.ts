import { defineConfig, devices } from "@playwright/test";
import { baseUrl } from "./e2e/settings";

/**
 * The browser tests of the core flows (e2e/), against a running installation: `npm run test:browsers`, settings in
 * e2e/settings.ts. The installed Google Chrome and Microsoft Edge, and Playwright's own Firefox, one after the other.
 */
export default defineConfig({
  testDir: "./e2e",
  testMatch: "*.spec.ts",
  globalSetup: "./e2e/setup.ts",
  // No limit on a test: an answer on the processor is slow; the waits that need one have their own.
  timeout: 0,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["./e2e/reporter.ts"]],
  use: {
    baseURL: baseUrl(),
    // The demonstration's reverse proxy signs with an authority of its own (make trust), which Firefox does not read
    // from the system.
    ignoreHTTPSErrors: true,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "chrome", use: { ...devices["Desktop Chrome"], channel: "chrome" } },
    { name: "msedge", use: { ...devices["Desktop Edge"], channel: "msedge" } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
  ],
});
