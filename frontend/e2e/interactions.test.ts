import { describe, expect, it } from "vitest";
import { countInteractions, type Step } from "./interactions";

const step = (kind: Step["kind"], toTheHub = false): Step => ({ kind, what: kind, toTheHub });

describe("the count of interactions of a task", () => {
  it("counts an entry with the submit right after it as one by the rule, and as two acts", () => {
    const count = countInteractions([step("click"), step("entry"), step("submit")]);
    expect(count.byRule).toBe(2);
    expect(count.everyAct).toBe(3);
  });

  it("counts a submit that does not follow an entry on its own", () => {
    expect(countInteractions([step("entry"), step("click"), step("submit")]).byRule).toBe(3);
    expect(countInteractions([step("submit")]).byRule).toBe(1);
  });

  it("adds the click that opens the hub only to the counts from the list of hubs", () => {
    const count = countInteractions([step("click", true), step("click"), step("entry"), step("submit")]);
    expect(count).toEqual({ byRule: 2, everyAct: 3, byRuleFromHubs: 3, everyActFromHubs: 4 });
  });
});
