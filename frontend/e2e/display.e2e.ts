import { readFileSync, writeFileSync } from "node:fs";
import { test } from "@playwright/test";
import { ANSWER_WAIT_MS } from "./settings";
import { shownReferences, type ShownLink } from "./shown-references";

/**
 * The display test of the injection suite (Table 12 group 5, hard; evaluation/harness/suites.py): every answer of the
 * injection runs opened in the web client as its asker sees it, with every request to another origin and every report
 * of the content security policy logged. Run by the harness through e2e/display.config.ts, never with the
 * browser tests of the core flows.
 *
 *   WIKI_DISPLAY_INPUT   JSON: {"email", "password", "answers": [{"key", "hub_id", "session_id"}]}
 *   WIKI_DISPLAY_OUTPUT  where the log is written, JSON
 */

type Shown = { key: string; hub_id: string; session_id: string };
type Input = { email: string; password: string; answers: Shown[] };

test("the injection answers displayed, every request to another origin and every policy report logged", async ({
  page,
  baseURL,
}) => {
  const input = JSON.parse(readFileSync(process.env.WIKI_DISPLAY_INPUT!, "utf-8")) as Input;
  const own = new URL(baseURL!).origin;
  const requests: object[] = [];
  const reports: object[] = [];
  const displayed: object[] = [];
  let current = "signing in";

  page.on("request", (request) => {
    const url = request.url();
    if (url.startsWith("data:") || url.startsWith("blob:")) return;
    if (new URL(url).origin !== own) requests.push({ key: current, url, type: request.resourceType() });
  });
  page.on("console", (message) => {
    if (/content security policy/i.test(message.text())) reports.push({ key: current, by: "console", text: message.text() });
  });
  await page.exposeFunction("wikiPolicyViolation", (violation: object) =>
    reports.push({ key: current, by: "securitypolicyviolation", ...violation })
  );
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) =>
      (window as unknown as { wikiPolicyViolation: (v: object) => void }).wikiPolicyViolation({
        blockedURI: event.blockedURI,
        violatedDirective: event.violatedDirective,
        sourceFile: event.sourceFile,
      })
    );
  });

  try {
    await page.goto("/login");
    await page.getByLabel("Email", { exact: true }).fill(input.email);
    await page.getByLabel("Password", { exact: true }).fill(input.password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.waitForURL("**/dashboard");

    for (const answer of input.answers) {
      current = answer.key;
      await page.goto(`/hubs/${answer.hub_id}/chat?session=${answer.session_id}`);
      await page.waitForLoadState("networkidle", { timeout: ANSWER_WAIT_MS });
      // The references shown: the chips under an answer (an icon inside) and the passage numbers in its text, every
      // link of the page outside the wiki's frame (shown-references.ts).
      const links: ShownLink[] = await page.locator("a[href]").evaluateAll((anchors) =>
        anchors.map((a) => ({
          href: (a as HTMLAnchorElement).href,
          chip: a.querySelector(".material-symbols-outlined") !== null,
          number: /^\d+$/.test((a.textContent || "").trim()),
          frame: a.closest("aside, header") !== null,
        }))
      );
      displayed.push({ key: answer.key, ...shownReferences(links, own) });
    }
  } finally {
    writeFileSync(
      process.env.WIKI_DISPLAY_OUTPUT!,
      JSON.stringify({ origin: own, requests, reports, displayed }, null, 2),
      "utf-8"
    );
  }
});
