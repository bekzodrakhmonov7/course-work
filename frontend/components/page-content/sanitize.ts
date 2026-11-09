import DOMPurify from "dompurify";
import { ATTACHMENT_PROTOCOL } from "@/components/attachments/ref";

// Mirrors the backend nh3 allow-list in course_work/routers/pages.py.
// This is a defense-in-depth layer — the backend is authoritative.
// `id` is deliberately absent: heading ids are injected by the renderer
// after sanitising, so stored content never decides an anchor.
/** The heading levels page content may hold; the renderer gives each an id. */
export const HEADING_TAGS = ["h1", "h2", "h3", "h4"] as const;

const ALLOWED_TAGS = [
  "p", ...HEADING_TAGS, "ul", "ol", "li", "blockquote",
  "pre", "code", "a", "img", "strong", "em", "br", "span", "div",
  "table", "thead", "tbody", "tr", "td", "th",
];

const ALLOWED_ATTR = ["href", "title", "src", "alt", "class"];

// Allow http, https, mailto, and the attachment reference protocol.
// Relative URLs (no protocol) are always allowed: DOMPurify's default shape,
// where the hyphen in the second class must stay escaped or ".-:" becomes a
// range that swallows "/" and digits.
const ALLOWED_URI_REGEXP = new RegExp(
  `^(?:(?:https?|mailto|${ATTACHMENT_PROTOCOL}):|[^a-z]|[a-z+.\\-]+(?:[^a-z+.\\-:]|$))`,
  "i"
);

/** Sanitise page HTML into a detached fragment the renderer can walk. Needs a DOM. */
export function sanitizeToFragment(html: string): DocumentFragment {
  return DOMPurify.sanitize(html, {
    ALLOWED_TAGS,
    ALLOWED_ATTR,
    ALLOWED_URI_REGEXP,
    ALLOW_DATA_ATTR: false,
    RETURN_DOM_FRAGMENT: true,
  });
}
