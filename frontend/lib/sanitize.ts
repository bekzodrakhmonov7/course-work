import DOMPurify from "dompurify";
import { ATTACHMENT_PROTOCOL } from "@/components/attachments/ref";

// Mirrors the backend nh3 allow-list in course_work/routers/pages.py.
// This is a defense-in-depth layer — the backend is authoritative.
const ALLOWED_TAGS = [
  "p", "h1", "h2", "h3", "h4", "ul", "ol", "li", "blockquote",
  "pre", "code", "a", "img", "strong", "em", "br", "span", "div",
  "table", "thead", "tbody", "tr", "td", "th",
];

const ALLOWED_ATTR = ["href", "title", "src", "alt", "class"];

// Allow http, https, mailto, and the attachment reference protocol.
// Relative URLs (no protocol) are always allowed.
const ALLOWED_URI_REGEXP = new RegExp(
  `^(?:(?:https?|mailto|${ATTACHMENT_PROTOCOL}):|[^a-z]|[a-z+.-]+(?:[^a-z+.-:]|$))`,
  "i"
);

export function sanitizeHtml(html: string): string {
  return DOMPurify.sanitize(html, {
    ALLOWED_TAGS,
    ALLOWED_ATTR,
    ALLOWED_URI_REGEXP,
    ALLOW_DATA_ATTR: false,
  }) as string;
}
