import AxeBuilder from "@axe-core/playwright";
import type { ElementHandle, Locator, Page } from "@playwright/test";
import { AXE_TAGS, ENABLED_RULES, classifyViolations } from "./criteria";
import { CONTAINERS, focusOrderBreaks, indicatorDiffers, type Box, type IndicatorStyle } from "./focus";
import type { BrowserRun, PageCheck, ScriptCheck } from "./report";

/** How many Tab presses may pass before a control counts as not reached. */
const MAX_TABS = 300;

const REFLOW_WIDTH = 320;

/** What the browser says of the focused element, measured once its transitions are over. */
interface Focused {
  isBody: boolean;
  label: string;
  box: Box;
  /** Of the element, then of its containers outwards. */
  style: IndicatorStyle[];
  inViewport: boolean;
  topmost: boolean;
}

/** In the page: the focused element as the checks need it; `isBody` when nothing has focus. */
async function measure(handle: ElementHandle): Promise<Focused> {
  return handle.evaluate(async (el: Element, containers: number) => {
    const isBody = el === document.body || el === document.documentElement;
    await Promise.all(el.getAnimations({ subtree: true }).map((a) => a.finished.catch(() => undefined)));
    const r = el.getBoundingClientRect();
    // The box in the page, so that the scrolling of a column does not reorder what Tab reached.
    let dx = 0;
    let dy = 0;
    for (let a = el.parentElement; a; a = a.parentElement) {
      dx += a.scrollLeft;
      dy += a.scrollTop;
    }
    const around: Element[] = [el];
    for (let a = el.parentElement; a && a !== document.body && around.length <= containers; a = a.parentElement) around.push(a);
    const indicator = (e: Element) => {
      const s = getComputedStyle(e);
      return { outlineStyle: s.outlineStyle, outlineWidth: s.outlineWidth, outlineColor: s.outlineColor, boxShadow: s.boxShadow };
    };
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height / 2;
    const hit = document.elementFromPoint(cx, cy);
    const name =
      el.getAttribute("aria-label") || el.getAttribute("title") || (el.textContent ?? "").trim().slice(0, 40);
    return {
      isBody,
      label: `${el.tagName.toLowerCase()} "${name}"`,
      box: { label: name, left: r.left + dx, top: r.top + dy, right: r.right + dx, bottom: r.bottom + dy },
      style: around.map(indicator),
      inViewport: r.top >= 0 && r.left >= 0 && r.bottom <= window.innerHeight && r.right <= window.innerWidth,
      topmost: hit !== null && (hit === el || el.contains(hit)),
    };
  }, CONTAINERS);
}

async function unfocusedStyle(handle: ElementHandle): Promise<IndicatorStyle[] | null> {
  return handle
    .evaluate(async (el: Element, containers: number) => {
      if (!el.isConnected) return null;
      await Promise.all(el.getAnimations({ subtree: true }).map((a) => a.finished.catch(() => undefined)));
      const around: Element[] = [el];
      for (let a = el.parentElement; a && a !== document.body && around.length <= containers; a = a.parentElement) around.push(a);
      return around.map((e) => {
        const s = getComputedStyle(e);
        return { outlineStyle: s.outlineStyle, outlineWidth: s.outlineWidth, outlineColor: s.outlineColor, boxShadow: s.boxShadow };
      });
    }, CONTAINERS)
    .catch(() => null);
}

function openDialogs(page: Page): Promise<number> {
  return page.evaluate(
    () =>
      [...document.querySelectorAll('dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"]')].filter(
        (d) => (d as HTMLElement).offsetParent !== null || d.tagName === "DIALOG"
      ).length
  );
}

/**
 * The checks of one browser's run, page by page: axe and reflow on each page of the flows, and the keyboard and focus
 * checks of every Tab press. Every check is recorded; a control Tab cannot reach stops the flow.
 */
export class Audit {
  readonly run: Pick<BrowserRun, "axe" | "pages">;
  private current: PageCheck | null = null;

  constructor(private readonly page: Page) {
    this.run = { axe: null, pages: [] };
  }

  private record(check: ScriptCheck) {
    this.current?.checks.push(check);
  }

  /** The failures so far: a violation of a listed criterion or a script check that did not hold. */
  failures(): string[] {
    return this.run.pages.flatMap((p) => [
      ...p.axe.failures.map((v) => `${p.page}: axe ${v.id} (${v.criteria.join(", ")}) on ${v.targets.join(", ")}`),
      ...p.checks.filter((c) => !c.ok).map((c) => `${p.page}: ${c.criterion} ${c.detail}`),
    ]);
  }

  /** A page of the flows reached: axe, then reflow at 320 CSS pixels. */
  async onPage(name: string): Promise<void> {
    await this.page.waitForLoadState("networkidle");
    const results = await new AxeBuilder({ page: this.page })
      .options({ rules: Object.fromEntries(ENABLED_RULES.map((id) => [id, { enabled: true }])) })
      .withTags(AXE_TAGS)
      .analyze();
    this.run.axe ??= {
      version: results.testEngine.version,
      rules: [...results.passes, ...results.violations, ...results.incomplete, ...results.inapplicable].map((r) => ({
        id: r.id,
        tags: r.tags,
      })),
    };
    this.current = { page: name, url: this.page.url(), axe: classifyViolations(results.violations), checks: [] };
    this.run.pages.push(this.current);
    await this.reflow();
  }

  private async reflow(): Promise<void> {
    const size = this.page.viewportSize() ?? { width: 1280, height: 720 };
    await this.page.setViewportSize({ width: REFLOW_WIDTH, height: size.height });
    const { scrollWidth, clientWidth } = await this.page.evaluate(
      () =>
        new Promise<{ scrollWidth: number; clientWidth: number }>((resolve) =>
          requestAnimationFrame(() =>
            requestAnimationFrame(() =>
              resolve({
                scrollWidth: document.documentElement.scrollWidth,
                clientWidth: document.documentElement.clientWidth,
              })
            )
          )
        )
    );
    await this.page.setViewportSize(size);
    const ok = scrollWidth <= clientWidth;
    this.record({
      criterion: "1.4.10",
      ok,
      detail: `at ${REFLOW_WIDTH} CSS pixels: scrollWidth ${scrollWidth} ${ok ? "<=" : ">"} clientWidth ${clientWidth}`,
    });
  }

  /**
   * Presses Tab until `target` has focus, or Shift+Tab when it comes before the focused element, as a keyboard user
   * goes back to a control they passed: Firefox starts Tab again from where focus last was, not from the top. Each
   * element focus reaches on the way is checked: no trap (2.1.2), focus visible (2.4.7), not obscured (2.4.11), no
   * change of context on focus (3.2.1), and the order (2.4.3).
   */
  async tabTo(target: Locator, what: string): Promise<void> {
    const isTarget = () => target.evaluate((el) => el === document.activeElement).catch(() => false);
    const backwards = await target
      .evaluate((el) => {
        const active = document.activeElement;
        if (!active || active === document.body || active === el) return false;
        return (el.compareDocumentPosition(active) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
      })
      .catch(() => false);
    const key = backwards ? "Shift+Tab" : "Tab";
    let segment: Box[] = [];
    let previous: { handle: ElementHandle; focused: Focused } | null = null;
    const counts = { visible: 0, notVisible: [] as string[], obscured: [] as string[], changed: [] as string[] };
    const orderBreaks: string[] = [];
    const endSegment = () => {
      const inOrder = backwards ? [...segment].reverse() : segment;
      orderBreaks.push(...focusOrderBreaks(inOrder).map((b) => `"${b.from}" then "${b.to}"`));
      segment = [];
    };
    const finish = () => {
      endSegment();
      if (previous) void previous.handle.dispose();
      const n = counts.visible + counts.notVisible.length;
      this.record({
        criterion: "2.4.7",
        ok: counts.notVisible.length === 0,
        detail: `Tab to ${what}: ${n} elements compared; no indicator on ${counts.notVisible.join(", ") || "none"}`,
      });
      this.record({
        criterion: "2.4.11",
        ok: counts.obscured.length === 0,
        detail: `Tab to ${what}: obscured or outside the viewport: ${counts.obscured.join(", ") || "none"}`,
      });
      this.record({
        criterion: "3.2.1",
        ok: counts.changed.length === 0,
        detail: `Tab to ${what}: a change of context on focus: ${counts.changed.join(", ") || "none"}`,
      });
      this.record({
        criterion: "2.4.3",
        ok: orderBreaks.length === 0,
        detail: `Tab to ${what}: out of visual order: ${orderBreaks.join(", ") || "none"}`,
      });
    };

    for (let presses = 0; !(await isTarget()); presses++) {
      if (presses >= MAX_TABS) {
        finish();
        this.record({ criterion: "2.1.1", ok: false, detail: `${what} not reached in ${MAX_TABS} presses of Tab` });
        throw new Error(`2.1.1: ${what} was not reached by Tab in ${MAX_TABS} presses`);
      }
      const url = this.page.url();
      const dialogs = await openDialogs(this.page);
      const press = async () => {
        await this.page.keyboard.press(key);
        return (await this.page.evaluateHandle(() => document.activeElement ?? document.body)).asElement()!;
      };
      const same = (h: ElementHandle) => (previous ? h.evaluate((a, b) => a === b, previous.handle) : false);
      let handle = await press();
      // Firefox leaves the page's last element for its own controls, keeping it as the active element: one press more
      // brings focus back to the page. A trap is an element no second press leaves either.
      if (previous && !previous.focused.isBody && (await same(handle))) {
        await handle.dispose();
        handle = await press();
      }
      const focused = await measure(handle);
      if (this.page.url() !== url || (await openDialogs(this.page)) > dialogs) counts.changed.push(focused.label);

      if (previous) {
        if (!previous.focused.isBody && (await same(handle))) {
          this.record({ criterion: "2.1.2", ok: false, detail: `${key} did not move focus off ${focused.label}` });
          finish();
          throw new Error(`2.1.2: ${key} did not move focus off ${focused.label}`);
        }
        if (!previous.focused.isBody) {
          const after = await unfocusedStyle(previous.handle);
          if (after) {
            if (indicatorDiffers(previous.focused.style, after)) counts.visible++;
            else counts.notVisible.push(previous.focused.label);
          }
        }
        await previous.handle.dispose();
      }
      if (focused.isBody) endSegment();
      else {
        segment.push(focused.box);
        if (!focused.inViewport || !focused.topmost) counts.obscured.push(focused.label);
      }
      previous = { handle, focused };
    }
    // The target itself: its indicator is compared once focus has left it, in leavesAndComesBack.
    finish();
    this.record({ criterion: "2.1.1", ok: true, detail: `${what} reached by ${key}` });
    await this.leavesAndComesBack(target, what);
  }

  /** Shift+Tab leaves the control and Tab comes back to it (2.1.2); its focus indicator is compared meanwhile (2.4.7). */
  private async leavesAndComesBack(target: Locator, what: string): Promise<void> {
    const handle = (await target.elementHandle())!;
    const focused = await measure(handle);
    await this.page.keyboard.press("Shift+Tab");
    const left = !(await target.evaluate((el) => el === document.activeElement));
    const unfocused = await unfocusedStyle(handle);
    await this.page.keyboard.press("Tab");
    const back = await target.evaluate((el) => el === document.activeElement);
    await handle.dispose();
    this.record({
      criterion: "2.1.2",
      ok: left && back,
      detail: `${what}: Shift+Tab ${left ? "leaves it" : "does not leave it"}, Tab ${back ? "comes back" : "does not come back"}`,
    });
    if (unfocused) {
      const ok = indicatorDiffers(focused.style, unfocused);
      this.record({ criterion: "2.4.7", ok, detail: `${what}: ${ok ? "an indicator" : "no indicator"} when focused` });
    }
  }

  /**
   * Character keys pressed outside a field must do nothing (2.1.4): G then A, the sidebar's shortcut for a system
   * administrator. When it leads away, the browser is sent back so that the flow goes on where it was.
   */
  async characterKeysDoNothing(): Promise<void> {
    const url = this.page.url();
    await this.page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    await this.page.keyboard.press("g");
    await this.page.keyboard.press("a");
    const moved = await this.page
      .waitForURL((u) => u.toString() !== url, { timeout: 3000 })
      .then(() => true, () => false);
    this.record({
      criterion: "2.1.4",
      ok: !moved,
      detail: moved
        ? `G then A, pressed outside a field, opened ${new URL(this.page.url()).pathname}; it cannot be turned off or remapped`
        : "G then A, pressed outside a field, did nothing",
    });
    if (moved) {
      await this.page.goBack();
      await this.page.waitForURL(url);
    }
  }

  /** Operates the focused control with a key and records whether it did what the flow needs (2.1.1). */
  async operate(key: "Enter" | "Space", what: string, done: () => Promise<unknown>): Promise<void> {
    await this.page.keyboard.press(key);
    try {
      await done();
      this.record({ criterion: "2.1.1", ok: true, detail: `${what} operated by ${key}` });
    } catch (e) {
      this.record({ criterion: "2.1.1", ok: false, detail: `${what} not operated by ${key}` });
      throw e;
    }
  }
}
