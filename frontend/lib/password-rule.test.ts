import { describe, expect, it } from "vitest";
import { containsEmail, containsName, refusedRequirement } from "./password-rule";

describe("the password rule as a page judges it", () => {
  it("finds one word of the name, whatever the letter case and without the space", () => {
    expect(containsName("ninapetrova2026!", "Nina Petrova")).toBe(true);
    expect(containsName("river-PETROVA-stone", "Nina Petrova")).toBe(true);
    expect(containsName("river-window-stone", "Nina Petrova")).toBe(false);
  });

  it("finds one word of the part of the address before the @", () => {
    expect(containsEmail("river-petrova-stone", "nina.petrova@example.com")).toBe(true);
    expect(containsEmail("river-example-stone", "nina.petrova@example.com")).toBe(false);
  });

  it("does not look for parts shorter than four characters", () => {
    expect(containsEmail("wednesday-morning-coffee", "ed@example.com")).toBe(false);
    expect(containsName("river-ann-stone-lee", "Ann Lee")).toBe(false);
    expect(refusedRequirement("wednesday-morning-coffee", { email: "ed@example.com", name: "Ed Li" }, null)).toBeNull();
  });
});
