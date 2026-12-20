import { expect, test } from "@playwright/test";
import { Audit } from "./checks";
import { ANSWER_WAIT_MS, TEST_PAGE, credentials, edgeInContainer, firefoxInContainer } from "./settings";

/** The browser of each project of playwright.config.ts, as the report names it. */
const BROWSERS: Record<string, string> = {
  chrome: "Google Chrome",
  msedge: edgeInContainer()
    ? "Microsoft Edge: the stable Linux build, installed in a container on the same computer"
    : "Microsoft Edge",
  firefox: firefoxInContainer()
    ? "Firefox: Playwright's Linux build in a container on the same computer"
    : "Firefox (Playwright's build)",
};

/**
 * The core flows (NFR-07, Table 12 group 12): sign in, open a hub, read a page, ask a question, open a reference,
 * sign out. Done by keyboard alone, with axe and the reflow check on each page of the flows and the focus checks on
 * every press of Tab. The hub and page are the run's own, made by setup.ts.
 */
test("the core flows by keyboard alone, with the accessibility checks", async ({ page, browser }, testInfo) => {
  const { email, password } = credentials();
  const hubId = process.env.WIKI_E2E_HUB_ID!;
  const pageId = process.env.WIKI_E2E_PAGE_ID!;
  const audit = new Audit(page);

  try {
    await page.goto("/login");
    await audit.onPage("Sign in");
    await audit.tabTo(page.getByLabel("Email", { exact: true }), "the email field");
    await page.keyboard.type(email);
    await audit.tabTo(page.getByLabel("Password", { exact: true }), "the password field");
    await page.keyboard.type(password);
    await audit.tabTo(page.getByRole("button", { name: "Sign in", exact: true }), "Sign in");
    await audit.operate("Enter", "Sign in", () => page.waitForURL("**/dashboard"));

    await audit.onPage("Hubs");
    await audit.tabTo(page.locator(`main a[href="/hubs/${hubId}"]`), "the run's hub");
    await audit.operate("Enter", "the run's hub", () => page.waitForURL(`**/hubs/${hubId}`));

    await audit.onPage("Hub");
    await audit.tabTo(page.locator(`main a[href="/hubs/${hubId}/pages/${pageId}"]`), "the run's page");
    await audit.operate("Enter", "the run's page", () => page.waitForURL(`**/hubs/${hubId}/pages/${pageId}`));
    await expect(page.getByText("underground garage on level B2")).toBeVisible();

    await audit.onPage("Page");
    await audit.tabTo(page.locator(`a[href="/hubs/${hubId}/chat"]`), "Chat");
    await audit.operate("Enter", "Chat", () => page.waitForURL(`**/hubs/${hubId}/chat`));

    const understand = page.getByRole("button", { name: "I understand" });
    const box = page.getByRole("textbox", { name: "Question" });
    await expect(understand.or(page.locator("textarea:not([disabled])")).first()).toBeVisible();
    await audit.onPage("Chat");
    if (await understand.isVisible()) {
      await audit.tabTo(understand, "I understand, of the AI notice");
      await audit.operate("Enter", "I understand", () => expect(box).toBeEnabled());
    }
    await audit.tabTo(box, "the question box");
    await page.keyboard.type(TEST_PAGE.question);
    await audit.operate("Enter", "the question box", () => expect(box).toHaveValue(""));

    // A source under the answer: a link to a page of the hub with its icon; the sidebar's page links have none.
    const reference = page
      .locator(`a[href^="/hubs/${hubId}/pages/"]`)
      .filter({ has: page.locator(".material-symbols-outlined") })
      .first();
    // The error banner, by its icon; not role "alert", which Next.js's route announcer has too.
    const failed = page.locator(".material-symbols-outlined", { hasText: /^error$/ }).locator("..");
    const ended = reference.or(page.getByText(/names no passage of the hub/)).or(failed).first();
    await expect(ended).toBeVisible({ timeout: ANSWER_WAIT_MS });
    if (!(await reference.isVisible())) {
      const why = (await failed.isVisible()) ? ` The chat says: ${await failed.innerText()}` : "";
      throw new Error(`The answer has no reference to open.${why}`);
    }

    await audit.onPage("Chat with the answer");
    await audit.tabTo(reference, "the answer's reference");
    await audit.operate("Enter", "the answer's reference", () => page.waitForURL(`**/hubs/${hubId}/pages/*`));
    await expect(page.getByText("underground garage on level B2")).toBeVisible();

    await audit.onPage("The referenced page");
    await audit.characterKeysDoNothing();
    await audit.tabTo(page.locator('button[title="Sign out"]'), "Sign out");
    await audit.operate("Enter", "Sign out", () => page.waitForURL("**/login"));
    await audit.onPage("Signed out");
  } finally {
    const run = {
      browser: BROWSERS[testInfo.project.name] ?? testInfo.project.name,
      version: browser.version(),
      ...audit.run,
    };
    await testInfo.attach("browser-run", { body: JSON.stringify(run), contentType: "application/json" });
  }

  expect(audit.failures(), "violations of the criteria of NFR-07").toEqual([]);
});
