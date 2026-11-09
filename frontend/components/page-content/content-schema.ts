import type { Extensions } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import Image from "@tiptap/extension-image";
import Placeholder from "@tiptap/extension-placeholder";
import { ATTACHMENT_PROTOCOL } from "@/components/attachments/ref";

/**
 * Content schema: what a Page may contain, stated once.
 *
 * Three things must agree on it: the editor (which nodes and marks it lets a
 * writer produce), the reader's sanitizer (which tags and attributes survive
 * `renderPageHtml`), and the backend sanitizer (nh3 in
 * `course_work/services/pages/_content.py`, which decides what is stored). Only the
 * first two are derived from this file; the backend is a hand-kept mirror
 * and is authoritative. The editor is narrowed to the sanitizers rather than
 * the sanitizers widened to StarterKit's defaults, so a writer is never
 * offered a format (deeper headings, rules, strike, underline) that would
 * vanish on save.
 *
 * Pure apart from constructing Tiptap extensions; no DOM needed.
 */

/** Heading depth page content may hold. The toolbar offers 1-3; 4 is reachable by markdown shortcut. */
export const HEADING_LEVELS = [1, 2, 3, 4] as const;
export type HeadingLevel = (typeof HEADING_LEVELS)[number];

/** The heading tags, derived from the levels; the renderer gives each an id. */
export const HEADING_TAGS: readonly `h${HeadingLevel}`[] = HEADING_LEVELS.map(
  (level) => `h${level}` as const
);

/**
 * Block-level tags. The table tags are reader-only until the editor gets a
 * table extension: they stay allowed so stored content keeps rendering.
 */
const BLOCK_TAGS = [
  "p",
  ...HEADING_TAGS,
  "ul",
  "ol",
  "li",
  "blockquote",
  "pre",
  "div",
  "table",
  "thead",
  "tbody",
  "tr",
  "td",
  "th",
] as const;

const INLINE_TAGS = ["strong", "em", "code", "a", "img", "br", "span"] as const;

/**
 * Attributes per tag, exactly as the backend keeps them. `class` is allowed
 * only where the editor writes it (`code.language-*`) or legacy content may
 * hold it; it is never allowed on `a`, so nothing in page content may rely on
 * a class to style a link (attachment links are styled by their `href`).
 */
export const ALLOWED_ATTRIBUTES: Readonly<Record<string, readonly string[]>> = {
  a: ["href", "title"],
  img: ["src", "alt"],
  span: ["class"],
  div: ["class"],
  code: ["class"],
  pre: ["class"],
};

/** URL schemes a link or image may use. Relative URLs are always allowed. */
export const URL_SCHEMES = ["http", "https", "mailto", ATTACHMENT_PROTOCOL] as const;

/**
 * One test for every URL the editor or sanitizer meets: one of the schemes
 * above, or no scheme at all (DOMPurify's default shape, where the hyphen in
 * the second class must stay escaped or ".-:" becomes a range that swallows
 * "/" and digits).
 */
export const ALLOWED_URI_REGEXP = new RegExp(
  `^(?:(?:${URL_SCHEMES.join("|")}):|[^a-z]|[a-z+.\\-]+(?:[^a-z+.\\-:]|$))`,
  "i"
);

/** Hint shown in an empty editor. */
const EMPTY_EDITOR_HINT = "Start writing...";

/**
 * The Tiptap extensions for a page editor, derived from the schema: StarterKit
 * without the pieces the sanitizers drop, links limited to the schema's URL
 * schemes and written with `href`/`title` only, block images without base64.
 *
 * Pasted HTML may still carry attributes outside the schema (an image's
 * width, a link's target); the sanitizers drop those on save, and that is
 * the only place the round trip is lossy.
 */
export function editorExtensions(): Extensions {
  return [
    StarterKit.configure({
      heading: { levels: [...HEADING_LEVELS] },
      horizontalRule: false,
      strike: false,
      underline: false,
      link: {
        protocols: [ATTACHMENT_PROTOCOL],
        // Tiptap defaults every link to target="_blank" rel="noopener ...";
        // neither sanitizer keeps them, so the editor does not write them.
        HTMLAttributes: { target: null, rel: null },
        isAllowedUri: (url) => !url || ALLOWED_URI_REGEXP.test(url.replace(/\s/g, "")),
      },
    }),
    Image.configure({ inline: false, allowBase64: false }),
    Placeholder.configure({ placeholder: EMPTY_EDITOR_HINT }),
  ];
}

/**
 * The DOMPurify configuration derived from the schema. DOMPurify's attribute
 * list is global, not per tag, so the frontend sanitizer is slightly wider
 * than the backend (it keeps `class` on any allowed tag); the backend is
 * authoritative. `id` is deliberately absent: heading ids are injected by the
 * renderer after sanitising, so stored content never decides an anchor.
 */
export const sanitizeConfig = {
  ALLOWED_TAGS: [...BLOCK_TAGS, ...INLINE_TAGS] as string[],
  ALLOWED_ATTR: Array.from(new Set(Object.values(ALLOWED_ATTRIBUTES).flat())),
  ALLOWED_URI_REGEXP,
};
