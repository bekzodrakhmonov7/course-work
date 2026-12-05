import { existsSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { ADMIN_GROUPS, ADMIN_SCREENS, HUB_SCREENS } from "./screens";

const APP = join(__dirname, "..", "app", "(wiki)");

/** The folders below `dir` that hold a screen. */
function screensIn(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && existsSync(join(dir, entry.name, "page.tsx")))
    .map((entry) => entry.name)
    .sort();
}

describe("the table of screens", () => {
  it("names every screen of the administration once, and no other", () => {
    const named = ADMIN_SCREENS.map((s) => s.segment);
    expect(new Set(named).size).toBe(named.length);
    expect([...named].sort()).toEqual(screensIn(join(APP, "admin")));
  });

  it("names every screen of a hub behind its gate once, and no other", () => {
    const named = HUB_SCREENS.map((s) => s.segment);
    expect(new Set(named).size).toBe(named.length);
    expect([...named].sort()).toEqual(screensIn(join(APP, "hubs", "[hubId]", "(screens)")));
  });

  it("puts each screen of the administration in a group the sidebar has", () => {
    for (const screen of ADMIN_SCREENS) expect(ADMIN_GROUPS).toContain(screen.group);
  });
});
