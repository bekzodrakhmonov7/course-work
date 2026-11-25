import { defineConfig, devices } from "@playwright/test";
import { FIREFOX_WSL_PORT, baseUrl, firefoxWsl } from "./e2e/settings";

/**
 * The browser tests of the core flows (e2e/), against a running installation: `npm run test:browsers`, settings in
 * e2e/settings.ts. The installed Google Chrome and Microsoft Edge, and Playwright's own Firefox, one after the other;
 * with WIKI_E2E_FIREFOX_WSL set, Playwright's Linux Firefox in that WSL 2 distribution (e2e/firefox-in-wsl.ts).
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
    // The browser tests do not check the installation's certificate, which the demonstration's own authority signs;
    // the report says so. The TLS configuration is checked separately.
    ignoreHTTPSErrors: true,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "chrome", use: { ...devices["Desktop Chrome"], channel: "chrome" } },
    { name: "msedge", use: { ...devices["Desktop Edge"], channel: "msedge" } },
    {
      name: "firefox",
      use: {
        ...devices["Desktop Firefox"],
        ...(firefoxWsl() ? { connectOptions: { wsEndpoint: `ws://127.0.0.1:${FIREFOX_WSL_PORT}/` } } : {}),
      },
    },
  ],
});
