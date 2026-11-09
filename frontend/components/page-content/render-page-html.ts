import { HEADING_TAGS } from "./content-schema";
import { sanitizeToFragment } from "./sanitize";

/** One heading of a page as the table of contents lists it. */
export interface TocEntry {
  /** The id the heading element carries in the rendered HTML. */
  id: string;
  /** The heading's text with inline markup flattened. */
  text: string;
  /** 1 for h1, up to the deepest heading page content may hold. */
  level: number;
}

export interface RenderedPage {
  /** Sanitised HTML in which every heading has an id. */
  html: string;
  toc: TocEntry[];
}

const HEADING_SELECTOR = HEADING_TAGS.join(", ");
const BLOCK_SELECTOR = [...HEADING_TAGS, "p", "li", "blockquote", "pre", "div", "tr", "br"].join(", ");
// Both functions need a DOM. During a server render they return nothing
// rather than the unsanitised input.
const hasDom = () => typeof document !== "undefined";

/**
 * Turn stored page HTML into what the reader shows: sanitised, with an id on
 * every heading and the table of contents that points at those ids. One walk
 * over one DOM fragment; pure apart from needing a DOM (browser or jsdom).
 */
export function renderPageHtml(html: string): RenderedPage {
  if (!html || !hasDom()) return { html: "", toc: [] };
  const fragment = sanitizeToFragment(html);
  const used = new Set<string>();
  const toc: TocEntry[] = [];

  fragment.querySelectorAll(HEADING_SELECTOR).forEach((heading, index) => {
    const text = collapseWhitespace(heading.textContent ?? "");
    const id = uniqueId(headingSlug(text) || `section-${index + 1}`, used);
    heading.setAttribute("id", id);
    toc.push({ id, text, level: Number(heading.tagName.charAt(1)) });
  });

  return { html: serialize(fragment), toc };
}

/**
 * The text of page HTML for a card or list: tags dropped, entities decoded,
 * whitespace collapsed, cut to `max` characters with an ellipsis.
 */
export function plainTextPreview(html: string, max: number): string {
  if (!html || !hasDom()) return "";
  const fragment = sanitizeToFragment(html);
  // Block boundaries become spaces so "<h1>A</h1><p>B</p>" reads "A B".
  fragment.querySelectorAll(BLOCK_SELECTOR).forEach((el) => el.after(" "));
  const text = collapseWhitespace(fragment.textContent ?? "");
  return text.length > max ? `${text.slice(0, max).trimEnd()}…` : text;
}

/** Lower-case; every run of non-letters/non-digits becomes one hyphen; no edge hyphens. */
function headingSlug(text: string): string {
  return text
    .normalize("NFC")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, "-")
    .replace(/^-+|-+$/g, "");
}

function uniqueId(base: string, used: Set<string>): string {
  let candidate = base;
  for (let n = 2; used.has(candidate); n++) candidate = `${base}-${n}`;
  used.add(candidate);
  return candidate;
}

function collapseWhitespace(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

function serialize(fragment: DocumentFragment): string {
  const holder = document.createElement("div");
  holder.appendChild(fragment);
  return holder.innerHTML;
}
