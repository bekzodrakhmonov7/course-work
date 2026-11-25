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
    trace: "retain-on-failure",
  },
  // The reverse proxy's authority must be trusted by the system (make trust): Chrome and Edge read the system's
  // authorities.
  projects: [
    { name: "chrome", use: { ...devices["Desktop Chrome"], channel: "chrome" } },
    { name: "msedge", use: { ...devices["Desktop Edge"], channel: "msedge" } },
    {
      name: "firefox",
      use: {
        ...devices["Desktop Firefox"],
        // Firefox keeps a list of authorities of its own. Told to read the system's (security.enterprise_roots.enabled)
        // it still refused the demonstration's authority, so it runs with certificate errors ignored, which the
        // report says. Never Chrome or Edge.
        ignoreHTTPSErrors: true,
      },
    },
  ],
});
