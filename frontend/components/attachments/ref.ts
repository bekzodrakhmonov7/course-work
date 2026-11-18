/**
 * Attachment reference: the stable pointer to an attachment that page content
 * stores. It never expires; the module fetches the bytes it points to only
 * when the page is shown. This file is the single place that knows its shape.
 */

/** Protocol name, as Tiptap's link extension and DOMPurify want it. */
export const ATTACHMENT_PROTOCOL = "attachment";

/** Prefix of every attachment reference, including the colon. */
export const ATTACHMENT_REF_PREFIX = `${ATTACHMENT_PROTOCOL}:`;

export function toAttachmentRef(attachment: { id: string } | string): string {
  const id = typeof attachment === "string" ? attachment : attachment.id;
  return `${ATTACHMENT_REF_PREFIX}${id}`;
}

/** The attachment id inside a reference, or null when the value is not one. */
export function parseAttachmentRef(value: string | null | undefined): string | null {
  if (!value || !value.startsWith(ATTACHMENT_REF_PREFIX)) return null;
  const id = value.slice(ATTACHMENT_REF_PREFIX.length);
  return id.length > 0 ? id : null;
}

/** The ids of the attachments that page content shows as an image or links to. */
export function attachmentsReferencedIn(html: string): Set<string> {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const refs = doc.querySelectorAll(`img[src^="${ATTACHMENT_REF_PREFIX}"], a[href^="${ATTACHMENT_REF_PREFIX}"]`);
  const ids = Array.from(refs, (el) => parseAttachmentRef(el.getAttribute(el.tagName === "IMG" ? "src" : "href")));
  return new Set(ids.filter((id): id is string => id !== null));
}
