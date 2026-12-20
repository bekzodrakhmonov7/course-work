import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { LEAST, judge, type Measured } from "./contrast";

/**
 * The two criteria the report of the core flows leaves "by hand", on the pages of the core flows, in Chrome:
 *
 *   1.4.11 Non-text Contrast: of every field, the boundary (its border or background, or those of the frame drawn
 *          around it) against the background beside it; of every control with an icon and no text, the icon against
 *          what it lies on; of every control, what appears on keyboard focus (outline, ring, changed border) against
 *          the background beside it. From computed styles; 3:1 at least (contrast.ts).
 *   2.4.6  Headings and Labels: every heading and every field's and control's accessible name listed, per page, for
 *          the reader of the report to judge; the script itself marks only a field or control with no name at all
 *          and a page with no heading.
 *
 * Also what the reflow check (1.4.10) saw at 320 CSS pixels on each page: the elements that reach beyond the window.
 *
 *   WIKI_BY_HAND_INPUT  JSON: {"email", "password", "hub_id", "page_id", "out"}; the member must have a chat session
 *                       with an answer in the hub (the walkthrough of NFR-05 leaves one).
 */

type Input = { email: string; password: string; hub_id: string; page_id: string; out: string };

/** In the page: every field and control that is seen, measured unfocused and focused. */
async function measureComponents(page: Page, name: string): Promise<Measured[]> {
  // Keyboard modality, so that :focus-visible applies to the focus the script gives.
  await page.keyboard.press("Tab");
  return page.evaluate(async (pageName: string) => {
    type Rgba = [number, number, number, number];
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
    const rgba = (colour: string): Rgba => {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = "rgba(0,0,0,0)";
      ctx.fillStyle = colour;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      return [r, g, b, Math.round((a / 255) * 1000) / 1000];
    };
    const over = (top: Rgba, under: Rgba): Rgba =>
      [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1) as Rgba;
    /** The opaque background an element is drawn on: its own and its ancestors', over white. */
    const backgroundOf = (el: Element | null): Rgba => {
      const layers: Rgba[] = [];
      for (let e = el; e; e = e.parentElement) {
        const c = rgba(getComputedStyle(e).backgroundColor);
        if (c[3] > 0) layers.push(c);
        if (c[3] === 1) break;
      }
      return layers.reverse().reduce((under, top) => over(top, under), [255, 255, 255, 1] as Rgba);
    };
    const shadows = (value: string): Rgba[] => {
      if (!value || value === "none") return [];
      return value.split(/,(?![^(]*\))/).flatMap((part) => {
        const colour = /^\s*((?:rgba?|color|oklch|oklab|hsla?|lab|lch)\([^)]*\)|#[0-9a-f]+|[a-z]+)/i.exec(part)?.[1];
        const lengths = part.replace(colour ?? "", "").trim().split(/\s+/).map(parseFloat);
        // offset-x, offset-y, blur, spread: a ring has a spread, or an offset.
        const drawn = lengths.some((n) => Math.abs(n) > 0);
        const c = colour ? rgba(colour) : null;
        return c && c[3] > 0 && drawn && !part.includes("inset") ? [c] : [];
      });
    };
    const state = (e: Element) => {
      const s = getComputedStyle(e);
      return {
        outline: s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0 ? s.outlineColor : null,
        own: s.outlineStyle === "auto",
        shadow: s.boxShadow,
        border: parseFloat(s.borderTopWidth) > 0 && s.borderTopStyle !== "none" ? s.borderTopColor : null,
      };
    };
    const seen = (e: Element) => {
      const r = e.getBoundingClientRect();
      const s = getComputedStyle(e);
      return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
    };
    const nameOf = (e: Element) =>
      (e.getAttribute("aria-label") || e.getAttribute("title") || (e as HTMLInputElement).placeholder ||
        (e.id && document.querySelector(`label[for="${CSS.escape(e.id)}"]`)?.textContent) ||
        (e.textContent ?? "")).trim().replace(/\s+/g, " ").slice(0, 60);
    const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

    // The focus the Tab press gave is taken away, so that every component is first measured unfocused.
    (document.activeElement as HTMLElement | null)?.blur();
    await wait(350);
    const out: unknown[] = [];
    const all = [...document.querySelectorAll('input:not([type="hidden"]), textarea, select, button, a[href], [role="button"], [contenteditable="true"]')]
      .filter(seen)
      .filter((e) => !(e as HTMLButtonElement).disabled);
    for (const el of all) {
      const tag = el.tagName.toLowerCase();
      const isField = ["input", "textarea", "select"].includes(tag) || el.getAttribute("contenteditable") === "true";
      const icons = [...el.querySelectorAll(".material-symbols-outlined")];
      let text = el.textContent ?? "";
      for (const i of icons) text = text.replace(i.textContent ?? "", "");
      const kind = isField ? "field" : text.trim() === "" && icons.length > 0 ? "icon" : "text";
      // The element, then the two containers around it: a frame may carry the border and the ring.
      const around: Element[] = [el];
      for (let a = el.parentElement; a && a !== document.body && around.length < 3; a = a.parentElement) around.push(a);
      // The frame of a field: the innermost of the three that has a border; the background beside it is its parent's.
      const framed = around.find((e) => state(e).border !== null) ?? el;
      const beside = backgroundOf(framed.parentElement);
      const boundary: Rgba[] = [];
      if (isField) {
        const border = state(framed).border;
        if (border) boundary.push(rgba(border));
        boundary.push(backgroundOf(framed));
      }
      const before = around.map(state);
      (el as HTMLElement).focus({ focusVisible: true } as FocusOptions);
      await wait(350);
      const after = around.map(state);
      const indicator: Rgba[] = [];
      let own = false;
      after.forEach((a, i) => {
        const b = before[i];
        if (a.outline && a.outline !== b.outline) {
          if (a.own) own = true;
          else indicator.push(rgba(a.outline));
        }
        if (a.shadow !== b.shadow) indicator.push(...shadows(a.shadow));
        if (a.border && a.border !== b.border) indicator.push(rgba(a.border));
      });
      (el as HTMLElement).blur();
      await wait(50);
      out.push({
        page: pageName, kind, name: `${tag} "${nameOf(el)}"`, beside, boundary,
        icon: kind === "icon" ? rgba(getComputedStyle(icons[0]).color) : null,
        iconOn: kind === "icon" ? backgroundOf(icons[0]) : null,
        indicator, browsersOwnOutline: own,
      });
    }
    return out as never;
  }, name);
}

/** In the page: the headings, and the fields and controls with the name a screen reader is given. */
async function headingsAndLabels(page: Page) {
  const headings = await page.evaluate(() =>
    [...document.querySelectorAll('h1, h2, h3, h4, h5, h6, [role="heading"]')]
      .filter((e) => (e as HTMLElement).offsetParent !== null)
      .map((e) => ({
        level: e.getAttribute("aria-level") ?? e.tagName.slice(1),
        text: (e.textContent ?? "").trim().replace(/\s+/g, " "),
      }))
  );
  // Playwright's accessibility tree: role and accessible name of everything in the page.
  const tree = await page.locator("body").ariaSnapshot();
  const named = tree
    .split("\n")
    .map((line) => /^\s*- (textbox|button|link|combobox|checkbox|searchbox|radio|switch)(?: "((?:[^"\\]|\\.)*)")?/.exec(line))
    .filter((m): m is RegExpExecArray => m !== null)
    .map((m) => ({ role: m[1], name: m[2] ?? "" }));
  return { headings, named, tree };
}

/**
 * At 320 CSS pixels: the document's widths and the elements that reach beyond the window, with the sidebar as the
 * page shows it (open) and, where the page has one, with the sidebar collapsed by its button.
 */
async function reflow(page: Page, shot: string) {
  const size = page.viewportSize()!;
  const measure = async (to: string) => {
    await page.waitForTimeout(500);
    const found = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
      beyond: [...document.querySelectorAll("body *")]
        .map((e) => ({ e, r: e.getBoundingClientRect() }))
        .filter(({ r }) => r.width > 0 && r.height > 0 && r.right > document.documentElement.clientWidth + 0.5)
        .map(({ e, r }) => ({
          element: `${e.tagName.toLowerCase()}.${String(e.className).split(/\s+/).slice(0, 4).join(".")}`,
          text: (e.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 50),
          left: Math.round(r.left), right: Math.round(r.right),
        })),
    }));
    await page.screenshot({ path: to, fullPage: true });
    return found;
  };
  await page.setViewportSize({ width: 320, height: size.height });
  const open = await measure(shot);
  let collapsed: typeof open | null = null;
  const collapse = page.locator('button[title="Collapse sidebar"]');
  if (await collapse.isVisible()) {
    await collapse.click();
    collapsed = await measure(shot.replace(/\.png$/, "-sidebar-collapsed.png"));
    await page.locator('button[title="Expand sidebar"]').click();
  }
  await page.setViewportSize(size);
  await page.waitForTimeout(300);
  return { ...open, sidebarCollapsed: collapsed };
}

test("non-text contrast, headings and labels on the pages of the core flows", async ({ page }) => {
  const input = JSON.parse(readFileSync(process.env.WIKI_BY_HAND_INPUT!, "utf-8")) as Input;
  mkdirSync(input.out, { recursive: true });
  const pages: Record<string, unknown>[] = [];
  const measured: Measured[] = [];

  const onPage = async (name: string) => {
    await page.waitForLoadState("networkidle");
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
    await page.screenshot({ path: path.join(input.out, `${slug}.png`), fullPage: true });
    const labels = await headingsAndLabels(page);
    writeFileSync(path.join(input.out, `${slug}.aria.yml`), labels.tree + "\n");
    const wide = await reflow(page, path.join(input.out, `${slug}-320.png`));
    measured.push(...(await measureComponents(page, name)));
    pages.push({ page: name, url: page.url(), headings: labels.headings, named: labels.named, reflow: wide });
  };

  await page.goto("/login");
  await onPage("Sign in");
  await page.getByLabel("Email", { exact: true }).fill(input.email);
  await page.getByLabel("Password", { exact: true }).fill(input.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL("**/dashboard");
  await onPage("Hubs");
  await page.goto(`/hubs/${input.hub_id}`);
  await onPage("Hub");
  await page.goto(`/hubs/${input.hub_id}/pages/${input.page_id}`);
  await onPage("Page");
  await page.goto(`/hubs/${input.hub_id}/chat`);
  await expect(page.getByRole("textbox", { name: "Question" })).toBeVisible();
  await onPage("Chat");
  await page.locator(`a[href^="/hubs/${input.hub_id}/chat?session="]`).first().click();
  await expect(page.locator(`a[href^="/hubs/${input.hub_id}/pages/"]`).filter({ has: page.locator(".material-symbols-outlined") }).first()).toBeVisible();
  await onPage("Chat with the answer");

  const judged = measured.map(judge);
  writeFileSync(path.join(input.out, "by-hand.json"), JSON.stringify({ least: LEAST, pages, measured, judged }, null, 2));
});
