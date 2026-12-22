import { defineConfig, devices } from "@playwright/test";
import { FIREFOX_SERVER_PORT, baseUrl, edgeInContainer, firefoxInContainer } from "./e2e/settings";

/**
 * The browser tests of the core flows (e2e/), against a running installation: `npm run test:browsers`, settings in
 * e2e/settings.ts. The installed Google Chrome and Microsoft Edge, and Playwright's own Firefox, one after the other;
 * Firefox is Playwright's Linux build in its container on Docker (e2e/firefox-in-container.ts) unless
 * WIKI_E2E_FIREFOX=local. With WIKI_E2E_EDGE=container, Edge is the stable Linux build installed into that container.
 */
// The browser in the container reaches the wiki through the network of the tests: the same address.
const inContainer = {
  connectOptions: { wsEndpoint: `ws://127.0.0.1:${FIREFOX_SERVER_PORT}/`, exposeNetwork: "<loopback>" },
};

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
    {
      name: "msedge",
      use: { ...devices["Desktop Edge"], channel: "msedge", ...(edgeInContainer() ? inContainer : {}) },
    },
    {
      name: "firefox",
      use: {
        ...devices["Desktop Firefox"],
        ...(firefoxInContainer() ? inContainer : {}),
      },
    },
  ],
});
