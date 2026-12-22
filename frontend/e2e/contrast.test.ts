import { describe, expect, it } from "vitest";
import { contrast, judge, over, type Measured, type Rgba } from "./contrast";

const white: Rgba = [255, 255, 255, 1];
const black: Rgba = [0, 0, 0, 1];

describe("the contrast of non-text parts (1.4.11)", () => {
  it("is 21:1 for black on white and 1:1 for a colour on itself", () => {
    expect(contrast(black, white)).toBeCloseTo(21, 5);
    expect(contrast(white, white)).toBeCloseTo(1, 5);
  });

  it("lays a colour that lets the background through over it first", () => {
    expect(over([0, 0, 0, 0.5], white)).toEqual([127.5, 127.5, 127.5, 1]);
    expect(contrast([0, 0, 0, 0], white)).toBeCloseTo(1, 5);
  });

  const field: Measured = {
    page: "p", kind: "field", name: "Email", beside: white, boundary: [[212, 212, 216, 1], white], icon: null,
    iconOn: null, indicator: [[37, 99, 235, 1]], browsersOwnOutline: false,
  };

  it("fails a field whose border is too faint beside the page, and passes its focus ring of the accent colour", () => {
    const judged = judge(field);
    expect(judged.component).toBeCloseTo(1.48, 1);
    expect(judged.componentOk).toBe(false);
    expect(judged.focusOk).toBe(true);
  });

  it("does not judge a control its text identifies, and fails a focus indicator that is not there", () => {
    const judged = judge({ ...field, kind: "text", indicator: [] });
    expect(judged.component).toBeNull();
    expect(judged.componentOk).toBe(true);
    expect(judged.focusOk).toBe(false);
  });

  it("leaves the browser's own outline unjudged, and judges an icon against what it lies on", () => {
    const judged = judge({ ...field, kind: "icon", icon: [82, 82, 91, 1], iconOn: white, indicator: [], browsersOwnOutline: true });
    expect(judged.focus).toBeNull();
    expect(judged.focusOk).toBe(true);
    expect(judged.componentOk).toBe(true);
  });
});
