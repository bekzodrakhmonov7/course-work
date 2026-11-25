/**
 * The WCAG 2.2 success criteria of NFR-07 and how the browser tests check each: by an axe rule, by a script of
 * Playwright, or by hand. The list is the author's (evaluation issue 10): keyboard, focus, contrast, labelling and
 * reflow. axe has no rule for 1.4.11, 2.1.2, 2.4.3, 2.4.7, 2.4.11, 1.4.10, 3.2.1 or 2.4.6, and only an experimental
 * one for 2.5.3.
 */

export type Category = "keyboard" | "focus" | "contrast" | "labelling" | "reflow";

export interface Criterion {
  /** The success criterion's number, e.g. "1.4.3". */
  id: string;
  name: string;
  category: Category;
  /** What the script of the tests checks for it; null when the script does not. */
  script: string | null;
  /** Left to the author: the report gives it an empty "checked by hand" column. */
  byHand: boolean;
}

const KEYBOARD_PASS = "the flows done by keyboard alone: every control they use reached by Tab and operated by Enter";

export const CRITERIA: Criterion[] = [
  { id: "2.1.1", name: "Keyboard", category: "keyboard", script: KEYBOARD_PASS, byHand: false },
  {
    id: "2.1.2",
    name: "No Keyboard Trap",
    category: "keyboard",
    script: "Tab moves focus off every element it reaches, and Shift+Tab then Tab leave and come back to every control the flows use",
    byHand: false,
  },
  {
    id: "2.1.4",
    name: "Character Key Shortcuts",
    category: "keyboard",
    script:
      "character keys pressed outside a field do nothing: G then A, once the sidebar's shortcut to the administration " +
      "(components/shell/sidebar.tsx), which had no way to be turned off or remapped and was removed (evaluation issue 14)",
    byHand: false,
  },
  {
    id: "2.4.3",
    name: "Focus Order",
    category: "focus",
    script: "each element Tab reaches is below the one before, right of it on the same line, or in a column right of it",
    byHand: false,
  },
  {
    id: "2.4.7",
    name: "Focus Visible",
    category: "focus",
    script: "the focused element's outline or box-shadow differs from its unfocused state",
    byHand: false,
  },
  {
    id: "2.4.11",
    name: "Focus Not Obscured (Minimum)",
    category: "focus",
    script: "the focused element is inside the viewport and is the topmost element at its centre",
    byHand: false,
  },
  {
    id: "3.2.1",
    name: "On Focus",
    category: "focus",
    script: "focusing an element changes no URL and opens no dialog",
    byHand: false,
  },
  { id: "1.4.3", name: "Contrast (Minimum)", category: "contrast", script: null, byHand: false },
  { id: "1.4.11", name: "Non-text Contrast", category: "contrast", script: null, byHand: true },
  { id: "1.3.1", name: "Info and Relationships", category: "labelling", script: null, byHand: false },
  { id: "2.4.6", name: "Headings and Labels", category: "labelling", script: null, byHand: true },
  { id: "2.5.3", name: "Label in Name", category: "labelling", script: null, byHand: false },
  { id: "3.3.2", name: "Labels or Instructions", category: "labelling", script: null, byHand: false },
  { id: "4.1.2", name: "Name, Role, Value", category: "labelling", script: null, byHand: false },
  {
    id: "1.4.10",
    name: "Reflow",
    category: "reflow",
    script: "at a window width of 320 CSS pixels, scrollWidth <= clientWidth on every page of the flows",
    byHand: false,
  },
];

/** The tags of the rules axe runs. */
export const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

/** Rules axe does not run by default, enabled by name: the experimental one of 2.5.3. */
export const ENABLED_RULES = ["label-content-name-mismatch"];

const LISTED = new Set(CRITERIA.map((c) => c.id));

/** The success criterion an axe tag names ("wcag143" is 1.4.3), or null for any other tag. */
export function criterionOfTag(tag: string): string | null {
  const m = /^wcag(\d)(\d)(\d+)$/.exec(tag);
  return m ? `${m[1]}.${m[2]}.${m[3]}` : null;
}

/** The success criteria an axe rule's tags name. */
export function criteriaOfTags(tags: string[]): string[] {
  return tags.map(criterionOfTag).filter((c): c is string => c !== null);
}

export interface AxeViolation {
  id: string;
  tags: string[];
  impact?: string | null;
  help: string;
  nodes: { target: unknown; html?: string }[];
}

export interface ClassifiedViolation {
  id: string;
  help: string;
  impact: string | null;
  criteria: string[];
  /** The elements it was found on, as axe names them. */
  targets: string[];
}

function classified(v: AxeViolation): ClassifiedViolation {
  return {
    id: v.id,
    help: v.help,
    impact: v.impact ?? null,
    criteria: criteriaOfTags(v.tags),
    targets: v.nodes.map((n) => (Array.isArray(n.target) ? n.target.join(" ") : String(n.target))),
  };
}

/** A violation of a rule tagged with a listed criterion fails the test; any other is a finding. */
export function classifyViolations(violations: AxeViolation[]): {
  failures: ClassifiedViolation[];
  findings: ClassifiedViolation[];
} {
  const all = violations.map(classified);
  return {
    failures: all.filter((v) => v.criteria.some((c) => LISTED.has(c))),
    findings: all.filter((v) => !v.criteria.some((c) => LISTED.has(c))),
  };
}
