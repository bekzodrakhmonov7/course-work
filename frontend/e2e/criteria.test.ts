import { describe, expect, it } from "vitest";
import { CRITERIA, classifyViolations, criterionOfTag } from "./criteria";

const violation = (id: string, tags: string[]) => ({ id, tags, impact: "serious", help: id, nodes: [] });

describe("the criteria of NFR-07", () => {
  it("are the fifteen the author listed, with 2.1.4 to show the client has no character-key shortcut", () => {
    expect(CRITERIA.map((c) => c.id)).toEqual([
      "2.1.1", "2.1.2", "2.1.4",
      "2.4.3", "2.4.7", "2.4.11", "3.2.1",
      "1.4.3", "1.4.11",
      "1.3.1", "2.4.6", "2.5.3", "3.3.2", "4.1.2",
      "1.4.10",
    ]);
  });

  it("leave 1.4.11 and 2.4.6 to be checked by hand, and check 2.1.4 by the script", () => {
    expect(CRITERIA.filter((c) => c.byHand).map((c) => c.id)).toEqual(["1.4.11", "2.4.6"]);
    expect(CRITERIA.find((c) => c.id === "2.1.4")?.script).toMatch(/G then A/);
  });

  it("are named by axe's tag of a success criterion", () => {
    expect(criterionOfTag("wcag143")).toBe("1.4.3");
    expect(criterionOfTag("wcag2411")).toBe("2.4.11");
    expect(criterionOfTag("wcag1410")).toBe("1.4.10");
    expect(criterionOfTag("wcag2aa")).toBeNull();
    expect(criterionOfTag("cat.color")).toBeNull();
  });
});

describe("a violation axe reports", () => {
  it("fails the test when its rule is tagged with a listed criterion, and is a finding otherwise", () => {
    const { failures, findings } = classifyViolations([
      violation("color-contrast", ["cat.color", "wcag2aa", "wcag143"]),
      violation("image-alt", ["wcag2a", "wcag111"]),
      violation("label-content-name-mismatch", ["wcag21a", "wcag253", "experimental"]),
    ]);
    expect(failures.map((v) => [v.id, v.criteria])).toEqual([
      ["color-contrast", ["1.4.3"]],
      ["label-content-name-mismatch", ["2.5.3"]],
    ]);
    expect(findings.map((v) => [v.id, v.criteria])).toEqual([["image-alt", ["1.1.1"]]]);
  });
});
