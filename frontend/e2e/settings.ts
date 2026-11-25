/**
 * The settings of a run of the browser tests, from the environment:
 *
 *   WIKI_E2E_URL         the wiki's address, https://localhost when unset (`make demo`)
 *   WIKI_E2E_EMAIL       a system administrator's email address (`make admin`)
 *   WIKI_E2E_PASSWORD    their password
 *   WIKI_E2E_REPORT_DIR  where the report is written, e2e-report/ when unset
 *   WIKI_E2E_FIREFOX     "container" when unset: Playwright's Linux Firefox in its container on Docker
 *                        (e2e/firefox-in-container.ts); "local": Playwright's Firefox where the tests run
 */

export function firefoxInContainer(): boolean {
  return (process.env.WIKI_E2E_FIREFOX || "container") === "container";
}

/** The port of Playwright's browser server in the Firefox container. */
export const FIREFOX_SERVER_PORT = 9333;

export function baseUrl(): string {
  return (process.env.WIKI_E2E_URL || "https://localhost").replace(/\/+$/, "");
}

export function reportDir(): string {
  return process.env.WIKI_E2E_REPORT_DIR || "e2e-report";
}

export function credentials(): { email: string; password: string } {
  const email = process.env.WIKI_E2E_EMAIL;
  const password = process.env.WIKI_E2E_PASSWORD;
  if (!email || !password) {
    throw new Error("Set WIKI_E2E_EMAIL and WIKI_E2E_PASSWORD to a system administrator's (make admin).");
  }
  return { email, password };
}

/** The page the tests make, and the question its text answers. */
export const TEST_PAGE = {
  title: "Visitor parking",
  content:
    "<p>Visitors to the office park in the underground garage on level B2. The garage gate opens with the code " +
    "that reception sends by email the day before the visit.</p>",
  question: "Where do visitors to the office park?",
};

/** How long an answer may take: the answering model may run on the processor. */
export const ANSWER_WAIT_MS = 15 * 60 * 1000;
