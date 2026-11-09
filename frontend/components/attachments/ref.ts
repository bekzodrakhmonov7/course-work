/**
 * Attachment reference: the stable pointer to an attachment that page content
 * stores. It never expires; the module exchanges it for a signed link only
 * when the page is shown. This file is the single place that knows its shape.
 */

/** Protocol name, as Tiptap's link extension and DOMPurify want it. */
export const ATTACHMENT_PROTOCOL = "attachment";

/** Prefix of every attachment reference, including the colon. */
export const ATTACHMENT_REF_PREFIX = `${ATTACHMENT_PROTOCOL}:`;

/** Class that marks a file (non-image) attachment link in page content. */
export const FILE_ATTACHMENT_CLASS = "file-attachment";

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
