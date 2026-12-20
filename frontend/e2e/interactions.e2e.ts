import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { MOST, countInteractions, type Step, type StepKind } from "./interactions";
import { ANSWER_WAIT_MS } from "./settings";

/**
 * The walkthrough of NFR-05 (Table 15, "walkthrough for the three-interaction count"): a member of a hub signs in
 * and does each of the four tasks with the fewest interactions the web client allows, by mouse and keyboard as a
 * person would. Every interaction is recorded and photographed, and counted by interactions.ts.
 *
 * Every task starts where signing in lands (the list of hubs); the click that opens the hub is recorded apart, so
 * that the count is given from the hub's page and from the list of hubs.
 *
 *   WIKI_WALK_INPUT  JSON: {"email", "password", "hub_id", "ask_question", "edit_page_id", "edit_text",
 *                           "upload_page_id", "upload_file", "out", "needles" (optional: the session cookies are
 *                           written there, for the search of the logs; not kept)}
 */

type Input = {
  email: string; password: string; hub_id: string; ask_question: string; edit_page_id: string; edit_text: string;
  upload_page_id: string; upload_file: string; out: string; needles?: string;
};

type Recorded = Step & { firstUseOnly?: boolean; url: string };

class Walk {
  readonly steps: Recorded[] = [];
  constructor(private readonly page: Page, private readonly dir: string, private readonly task: string) {}

  /** One interaction: done, then photographed. */
  async act(kind: StepKind, what: string, how: () => Promise<unknown>, flags: Partial<Recorded> = {}): Promise<void> {
    await how();
    const screenshot = `${this.task}-${String(this.steps.length + 1).padStart(2, "0")}-${kind}.png`;
    await this.page.waitForTimeout(700);
    await this.page.screenshot({ path: path.join(this.dir, screenshot) });
    this.steps.push({ kind, what, screenshot, url: this.page.url(), ...flags });
  }

  async openHub(hubId: string): Promise<void> {
    await this.page.goto("/dashboard");
    const hub = this.page.locator(`main a[href="/hubs/${hubId}"]`);
    await expect(hub).toBeVisible();
    await this.page.screenshot({ path: path.join(this.dir, `${this.task}-00-start.png`) });
    await this.act("click", "the hub, in the list of hubs", async () => {
      await hub.click();
      await this.page.waitForURL(`**/hubs/${hubId}`);
    }, { toTheHub: true });
  }
}

function counted(steps: Recorded[]) {
  return { ...countInteractions(steps), steps };
}

test("the four tasks of NFR-05 with the fewest interactions", async ({ page, context }) => {
  const input = JSON.parse(readFileSync(process.env.WIKI_WALK_INPUT!, "utf-8")) as Input;
  mkdirSync(input.out, { recursive: true });
  const result: Record<string, unknown> = { most: MOST, rule: "one click, one key press that acts, or one entry with its submit is one interaction" };
  const hubId = input.hub_id;
  const click = (l: Locator) => l.click();

  try {
    await page.goto("/login");
    await page.getByLabel("Email", { exact: true }).fill(input.email);
    await page.getByLabel("Password", { exact: true }).fill(input.password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.waitForURL((u) => !u.pathname.startsWith("/login"));
    await page.waitForLoadState("networkidle");
    result.lands_on = new URL(page.url()).pathname;
    await page.screenshot({ path: path.join(input.out, "landing.png") });
    if (input.needles) {
      const cookies = (await context.cookies()).filter((c) => c.value.length >= 12);
      writeFileSync(input.needles, JSON.stringify(cookies.map((c) => ({
        kind: "session token", label: `the member's browser session of the walkthrough, cookie ${c.name}`, value: c.value,
      }))));
    }

    // 1. Asking. The first question of a person's life in the wiki has the AI notice before it.
    const ask = new Walk(page, input.out, "ask");
    await ask.openHub(hubId);
    await ask.act("click", "Chat, in the sidebar", async () => {
      await click(page.locator(`a[href="/hubs/${hubId}/chat"]`).first());
      await page.waitForURL(`**/hubs/${hubId}/chat`);
    });
    const understand = page.getByRole("button", { name: "I understand" });
    const box = page.getByRole("textbox", { name: "Question" });
    await expect(understand.or(page.locator("textarea:not([disabled])")).first()).toBeVisible();
    result.ai_notice_shown = await understand.isVisible();
    if (result.ai_notice_shown) {
      await ask.act("click", "I understand, of the AI notice (before a person's first question only)", async () => {
        await click(understand);
        await expect(box).toBeEnabled();
      }, { firstUseOnly: true });
    }
    result.question_box_has_focus = await box.evaluate((el) => el === document.activeElement);
    await ask.act("entry", "the question, typed into the question box", async () => {
      if (!result.question_box_has_focus) await box.click();
      await page.keyboard.type(input.ask_question);
    });
    await ask.act("submit", "Enter", async () => {
      await page.keyboard.press("Enter");
      await expect(box).toHaveValue("");
    });
    const reference = page
      .locator(`a[href^="/hubs/${hubId}/pages/"]`)
      .filter({ has: page.locator(".material-symbols-outlined") })
      .first();
    const failed = page.locator(".material-symbols-outlined", { hasText: /^error$/ }).locator("..");
    await expect(reference.or(page.getByText(/names no passage of the hub/)).or(failed).first()).toBeVisible({ timeout: ANSWER_WAIT_MS });
    await page.screenshot({ path: path.join(input.out, "ask-answer.png"), fullPage: true });
    result.answer_has_reference = await reference.isVisible();
    result.chat_text = await page.locator("body").innerText();
    result.ask_first_question = counted(ask.steps);
    result.ask_later_question = counted(ask.steps.filter((s) => !s.firstUseOnly));
    expect(result.answer_has_reference, "the answer has a reference to open").toBe(true);

    // 2. Opening a reference: from the answer on the screen.
    const open = new Walk(page, input.out, "reference");
    const href = await reference.getAttribute("href");
    await open.act("click", `the reference under the answer (${await reference.innerText()})`.replace(/\s+/g, " "), async () => {
      await click(reference);
      await page.waitForURL(`**${href!.split("#")[0].split("?")[0]}**`);
    });
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: path.join(input.out, "reference-opened.png"), fullPage: true });
    result.reference_opened = page.url();
    result.open_reference = counted(open.steps);

    // 3. Editing a page.
    const edit = new Walk(page, input.out, "edit");
    await edit.openHub(hubId);
    await edit.act("click", "the page, in the hub's list of pages", async () => {
      await click(page.locator(`main a[href="/hubs/${hubId}/pages/${input.edit_page_id}"]`));
      await page.waitForURL(`**/hubs/${hubId}/pages/${input.edit_page_id}`);
    });
    await edit.act("click", "Edit page", async () => {
      await click(page.locator('button[title="Edit page"]'));
      await page.waitForURL("**/edit");
      await expect(page.locator(".ProseMirror")).toBeVisible();
    });
    result.editor_has_focus = await page.locator(".ProseMirror").evaluate((el) => el.contains(document.activeElement) || el === document.activeElement);
    await edit.act("entry", "a sentence typed at the end of the text (the cursor placed there by a click)", async () => {
      await page.locator(".ProseMirror p").last().click();
      await page.keyboard.press("End");
      await page.keyboard.type(" " + input.edit_text);
    });
    await edit.act("submit", "Save", async () => {
      await click(page.getByRole("button", { name: /Save$/ }));
      await page.waitForURL(`**/hubs/${hubId}/pages/${input.edit_page_id}`);
    });
    await expect(page.getByText(input.edit_text)).toBeVisible();
    await page.screenshot({ path: path.join(input.out, "edit-saved.png"), fullPage: true });
    result.edit = counted(edit.steps);

    // 4. Uploading a file to a page.
    const upload = new Walk(page, input.out, "upload");
    await upload.openHub(hubId);
    await upload.act("click", "the page, in the hub's list of pages", async () => {
      await click(page.locator(`main a[href="/hubs/${hubId}/pages/${input.upload_page_id}"]`));
      await page.waitForURL(`**/hubs/${hubId}/pages/${input.upload_page_id}`);
    });
    await upload.act("click", "Edit page", async () => {
      await click(page.locator('button[title="Edit page"]'));
      await page.waitForURL("**/edit");
      await expect(page.locator(".ProseMirror")).toBeVisible();
    });
    await upload.act("click", "Attach file, in the editor's toolbar", async () => {
      await click(page.locator('button[title="Attach file"]'));
      await expect(page.getByRole("button", { name: "Choose a file to upload" })).toBeVisible();
    });
    const chooser = page.waitForEvent("filechooser");
    await upload.act("click", "Choose a file to upload (opens the system's file dialog)", () =>
      click(page.getByRole("button", { name: "Choose a file to upload" }))
    );
    await upload.act("entry", "the file, chosen in the system's file dialog", async () => {
      await (await chooser).setFiles(input.upload_file);
      await expect(page.getByText(path.basename(input.upload_file)).first()).toBeVisible();
    });
    const sent = page.waitForResponse((r) => r.request().method() === "POST" && /\/attachments$/.test(new URL(r.url()).pathname));
    await upload.act("submit", "Upload & Insert", async () => {
      await click(page.getByRole("button", { name: /Upload( & Insert)?$/ }));
      result.upload_status = (await sent).status();
    });
    result.upload = counted(upload.steps);
    // Not part of the upload: the file is stored now; Save keeps the link to it in the page's text.
    await page.getByRole("button", { name: /Save$/ }).click();
    await page.waitForURL(`**/hubs/${hubId}/pages/${input.upload_page_id}`);
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: path.join(input.out, "upload-saved.png"), fullPage: true });
    result.page_after_upload = await page.locator("body").innerText();
  } finally {
    writeFileSync(path.join(input.out, "walkthrough.json"), JSON.stringify(result, null, 2), "utf-8");
  }
});
