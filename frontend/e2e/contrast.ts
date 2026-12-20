/**
 * WCAG 2.2 1.4.11 (Non-text Contrast) by script, on what the browser computed: the contrast of what shows where a
 * user interface component is (a field's boundary, the icon of a control with no text) and of its focus indicator
 * against the colour beside it. 3:1 at least. Colours are [red, green, blue, alpha], 0 to 255 and 0 to 1.
 */

export type Rgba = [number, number, number, number];

export const LEAST = 3;

/** A colour that lets the one under it through, laid over an opaque one. */
export function over(top: Rgba, under: Rgba): Rgba {
  const a = top[3];
  return [0, 1, 2].map((i) => top[i] * a + under[i] * (1 - a)).concat(1) as Rgba;
}

/** Relative luminance of an opaque sRGB colour (WCAG 2.2). */
export function luminance(c: Rgba): number {
  const [r, g, b] = [0, 1, 2].map((i) => {
    const v = c[i] / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** The contrast ratio of a colour, laid over `beside` where it lets it through, against `beside`. */
export function contrast(colour: Rgba, beside: Rgba): number {
  const [a, b] = [luminance(over(colour, beside)), luminance(beside)];
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

/** What the browser measured of one component. */
export interface Measured {
  page: string;
  /** "field" (input, textarea, select), "icon" (a control whose only content is an icon), "text" (a control with text). */
  kind: "field" | "icon" | "text";
  name: string;
  /** The background beside the component, opaque. */
  beside: Rgba;
  /** A field: the colours that draw its boundary (its border, its own background), of itself or the frame around it. */
  boundary: Rgba[];
  /** An icon control: the icon's colour, and the background it lies on. */
  icon: Rgba | null;
  iconOn: Rgba | null;
  /** What appears on focus: the outline, the rings of the box-shadow, a border whose colour changed. Empty: nothing. */
  indicator: Rgba[];
  /** The outline is the browser's own (`auto`), which the browser draws in two colours. */
  browsersOwnOutline: boolean;
}

export interface Judged {
  page: string;
  kind: string;
  name: string;
  /** The best contrast of what identifies the component; null where its text identifies it (1.4.3 is its criterion). */
  component: number | null;
  /** The best contrast of its focus indicator; null where the browser's own outline is the indicator. */
  focus: number | null;
  componentOk: boolean;
  focusOk: boolean;
}

const best = (colours: Rgba[], beside: Rgba) => Math.max(0, ...colours.map((c) => contrast(c, beside)));

export function judge(m: Measured): Judged {
  const component =
    m.kind === "field" ? best(m.boundary, m.beside) : m.kind === "icon" && m.icon ? contrast(m.icon, m.iconOn ?? m.beside) : null;
  const focus = m.browsersOwnOutline ? null : best(m.indicator, m.beside);
  return {
    page: m.page,
    kind: m.kind,
    name: m.name,
    component: component === null ? null : Math.round(component * 100) / 100,
    focus: focus === null ? null : Math.round(focus * 100) / 100,
    componentOk: component === null || component >= LEAST,
    focusOk: focus === null || focus >= LEAST,
  };
}
