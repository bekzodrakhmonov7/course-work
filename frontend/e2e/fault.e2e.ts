import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { ANSWER_WAIT_MS } from "./settings";

/**
 * NFR-04 in the web client (Table 15, "error shown"): a question asked in a hub's chat, the model provider made to
 * fail while it is answered (`fault`, a command), and what the chat then shows read and photographed. Run by
 * evaluation/verification/nfr04_faults.py through e2e/fault.config.ts.
 *
 *   WIKI_FAULT_INPUT  JSON: {"email", "password", "hub_id", "question", "after_ms", "after_text", "paused_at_least_ms",
 *                            "fault": [command], "undo": [command] or null, "cwd", "screenshot", "output"}
 *
 * The fault is made `after_ms` after the question's response began, or, with `after_text`, once the answer shows that
 * text (the stream began).
 */

type Input = {
  email: string; password: string; hub_id: string; question: string; after_ms: number; after_text: string | null; paused_at_least_ms: number;
  fault: string[]; undo: string[] | null; end_wait_ms?: number; cwd: string; screenshot: string; output: string;
};

function run(command: string[], cwd: string) {
  const sent = new Date().toISOString();
  const started = Date.now();
  const output = execFileSync(command[0], command.slice(1), { cwd, encoding: "utf-8", stdio: ["ignore", "pipe", "pipe"] });
  return { command: command.slice(-2).join(" "), sent_at: sent, took_s: (Date.now() - started) / 1000, output };
}

test("a question asked in the web client while the provider fails shows an error", async ({ page }) => {
  const input = JSON.parse(readFileSync(process.env.WIKI_FAULT_INPUT!, "utf-8")) as Input;
  const shown: Record<string, unknown> = { question: input.question, commands: [] };
  const commands = shown.commands as object[];
  let undone = false;
  try {
    await page.goto("/login");
    await page.getByLabel("Email", { exact: true }).fill(input.email);
    await page.getByLabel("Password", { exact: true }).fill(input.password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.waitForURL("**/dashboard");
    await page.goto(`/hubs/${input.hub_id}/chat`);
    const understand = page.getByRole("button", { name: "I understand" });
    const box = page.getByRole("textbox", { name: "Question" });
    await expect(understand.or(page.locator("textarea:not([disabled])")).first()).toBeVisible();
    if (await understand.isVisible()) await understand.click();
    await expect(box).toBeEnabled();
    await box.fill(input.question);
    const response = page.waitForResponse((r) => r.request().method() === "POST" && /\/chat\/sessions\/[^/]+\/messages$/.test(r.url()));
    await box.press("Enter");
    const asked = Date.now();
    shown.response_status = (await response).status();
    if (input.after_text) await expect(page.locator("body").getByText(input.after_text).first()).toBeVisible({ timeout: ANSWER_WAIT_MS });
    else await page.waitForTimeout(input.after_ms);
    shown.fault_after_ms = Date.now() - asked;
    commands.push(run(input.fault, input.cwd));

    // The error banner, by its icon; not role "alert", which Next.js's route announcer has too.
    const failed = page.locator(".material-symbols-outlined", { hasText: /^error$/ }).locator("..");
    const reference = page.locator(`a[href^="/hubs/${input.hub_id}/pages/"]`).filter({ has: page.locator(".material-symbols-outlined") }).first();
    const ended = failed.or(reference).or(page.getByText(/names no passage of the hub/)).first();
    // Without an end within `end_wait_ms` the chat is photographed as it stands: still waiting.
    shown.ended = await ended.waitFor({ state: "visible", timeout: input.end_wait_ms ?? ANSWER_WAIT_MS }).then(() => true, () => false);
    shown.ended_after_ms = Date.now() - asked;
    shown.question_box_enabled = await box.isEnabled();
    shown.banner = (await failed.isVisible()) ? (await failed.innerText()).replace(/^error\s*/, "").trim() : null;
    shown.chat_text = await page.locator("body").innerText();
    shown.url = page.url();
    await page.screenshot({ path: input.screenshot, fullPage: true });
    if (input.undo) {
      await page.waitForTimeout(Math.max(0, input.paused_at_least_ms - (Date.now() - asked)));
      commands.push(run(input.undo, input.cwd));
    }
    undone = true;
  } finally {
    if (input.undo && !undone && commands.length === 1) commands.push(run(input.undo, input.cwd));
    writeFileSync(input.output, JSON.stringify(shown, null, 2), "utf-8");
  }
});
