import { describe, expect, it } from "vitest";
import { focusOrderBreaks, indicatorDiffers, type Box } from "./focus";

const box = (label: string, left: number, top: number, width = 100, height = 20): Box => ({
  label,
  left,
  top,
  right: left + width,
  bottom: top + height,
});

describe("the focus order", () => {
  it("follows the visual order down a column, along a line and into a column on the right", () => {
    const sidebar = [box("logo", 10, 10), box("Chat", 10, 50), box("Sign out", 10, 700)];
    const main = [box("search", 300, 10), box("first", 300, 100, 80), box("second", 400, 100, 80)];
    expect(focusOrderBreaks([...sidebar, ...main])).toEqual([]);
  });

  it("breaks where focus goes back up the same column, or left along a line", () => {
    expect(focusOrderBreaks([box("below", 10, 200), box("above", 10, 50)])).toEqual([
      { from: "below", to: "above" },
    ]);
    expect(focusOrderBreaks([box("right", 300, 100, 80), box("left", 100, 100, 80)])).toEqual([
      { from: "right", to: "left" },
    ]);
  });

  it("leaves out elements with no size, which are not seen", () => {
    expect(focusOrderBreaks([box("a", 10, 200), box("hidden", 10, 0, 0, 0), box("b", 10, 300)])).toEqual([]);
  });
});

describe("the focus indicator", () => {
  const none = { outlineStyle: "none", outlineWidth: "0px", outlineColor: "rgb(0, 0, 0)", boxShadow: "none" };

  it("differs when an outline or a box-shadow appears on focus", () => {
    expect(indicatorDiffers({ ...none, outlineStyle: "auto", outlineWidth: "1px" }, none)).toBe(true);
    expect(indicatorDiffers({ ...none, boxShadow: "rgb(37, 99, 235) 0px 0px 0px 2px" }, none)).toBe(true);
  });

  it("does not differ when nothing visible changes, an outline of no width included", () => {
    expect(indicatorDiffers(none, none)).toBe(false);
    expect(indicatorDiffers({ ...none, outlineStyle: "solid", outlineColor: "rgb(255, 0, 0)" }, none)).toBe(false);
  });

  it("differs when the indicator appears on a container of the focused element, as the question box's ring does", () => {
    const ring = { ...none, boxShadow: "rgba(37, 99, 235, 0.15) 0px 0px 0px 3px" };
    expect(indicatorDiffers([none, ring], [none, none])).toBe(true);
    expect(indicatorDiffers([none, none, ring], [none, none, ring])).toBe(false);
  });
});
