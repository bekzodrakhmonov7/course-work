/**
 * The checks of focus that axe cannot make, on what the browser measured: the order Tab reaches elements in
 * (2.4.3) and whether focus shows (2.4.7).
 */

/** An element Tab reached: its name in the report and its box, in CSS pixels of the page. */
export interface Box {
  label: string;
  left: number;
  top: number;
  right: number;
  bottom: number;
}

/** Pixels of slack, for borders and rounding. */
const SLACK = 2;

function sameLine(a: Box, b: Box): boolean {
  return b.top < a.bottom && b.bottom > a.top;
}

/**
 * Where the order Tab reached `boxes` in leaves the visual order: each element must be below the one before, right
 * of it on the same line, or in a column right of it (the sidebar, then the page beside it). Elements with no size
 * are not seen and are left out.
 */
export function focusOrderBreaks(boxes: Box[]): { from: string; to: string }[] {
  const seen = boxes.filter((b) => b.right > b.left && b.bottom > b.top);
  const breaks: { from: string; to: string }[] = [];
  for (let i = 1; i < seen.length; i++) {
    const [prev, next] = [seen[i - 1], seen[i]];
    const inColumnRight = next.left >= prev.right - SLACK;
    const rightOnLine = sameLine(prev, next) && next.left >= prev.left - SLACK;
    const below = !sameLine(prev, next) && next.top >= prev.top - SLACK;
    if (!(inColumnRight || rightOnLine || below)) breaks.push({ from: prev.label, to: next.label });
  }
  return breaks;
}

/** The computed style that draws a focus indicator. */
export interface IndicatorStyle {
  outlineStyle: string;
  outlineWidth: string;
  outlineColor: string;
  boxShadow: string;
}

function outline(s: IndicatorStyle): string {
  return s.outlineStyle !== "none" && parseFloat(s.outlineWidth) > 0
    ? `${s.outlineStyle} ${s.outlineWidth} ${s.outlineColor}`
    : "none";
}

function differs(focused: IndicatorStyle, unfocused: IndicatorStyle): boolean {
  return outline(focused) !== outline(unfocused) || focused.boxShadow !== unfocused.boxShadow;
}

/** How many elements around the focused one are compared with it: its parent and the parent of that. */
export const CONTAINERS = 2;

/**
 * Whether the outline or box-shadow when focused differs from the unfocused state: the element's own, or that of a
 * container drawn around it (the question box's ring is on the frame that holds the field). Each list is the element,
 * then its containers outwards; a single style is the element alone.
 */
export function indicatorDiffers(
  focused: IndicatorStyle | IndicatorStyle[],
  unfocused: IndicatorStyle | IndicatorStyle[]
): boolean {
  const [f, u] = [[focused].flat(), [unfocused].flat()];
  return f.some((style, i) => u[i] !== undefined && differs(style, u[i]));
}
