/**
 * The attachment types the wiki accepts, told by the file name's extension.
 * Mirrors course_work/services/attachments/_types.py; the server stays
 * authoritative. SVG, HTML and XML are left out on purpose: a browser runs
 * what they carry. Images, legacy Word and RTF are not searchable: the wiki
 * reads no text from them.
 */

export interface AttachmentType {
  contentType: string;
  /** The extensions of the file names it is told by, lower case. */
  extensions: readonly string[];
  /** Whether its text becomes passages of the search index; the others are only kept, downloaded or shown. */
  searchable: boolean;
  isImage: boolean;
  isText: boolean;
  /** For text: whether it may open as HTML does, as Markdown may. The other text types are refused when they do. */
  mayOpenWithMarkup: boolean;
  /**
   * For Word, Excel and PowerPoint, which share the ZIP signature: the folder of the archive that tells them
   * apart ("word/"); null for the others.
   */
  archiveFolder: string | null;
}

const type = (
  contentType: string,
  extensions: string[],
  kind: "document" | "text" | "markdown" | "image" = "document",
  searchable = kind !== "image"
): AttachmentType => ({
  contentType,
  extensions,
  searchable,
  isImage: kind === "image",
  isText: kind === "text" || kind === "markdown",
  mayOpenWithMarkup: kind === "markdown",
  archiveFolder: null,
});

const office = (contentType: string, extension: string, archiveFolder: string): AttachmentType => ({
  ...type(contentType, [extension]),
  archiveFolder,
});

export const ATTACHMENT_TYPES: readonly AttachmentType[] = [
  type("application/pdf", ["pdf"]),
  office("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx", "word/"),
  type("application/msword", ["doc"], "document", false),
  office("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx", "xl/"),
  office("application/vnd.openxmlformats-officedocument.presentationml.presentation", "pptx", "ppt/"),
  type("application/rtf", ["rtf"], "document", false),
  // Markdown may hold HTML, and a README often opens with it.
  type("text/markdown", ["md"], "markdown"),
  type("text/plain", ["txt"], "text"),
  type("text/csv", ["csv"], "text"),
  type("application/json", ["json"], "text"),
  type("application/x-yaml", ["yaml", "yml"], "text"),
  type("image/png", ["png"], "image"),
  type("image/jpeg", ["jpg", "jpeg"], "image"),
  type("image/gif", ["gif"], "image"),
  type("image/webp", ["webp"], "image"),
];

/** The longest name an attachment may have, in characters (Unicode code points), as the server counts them. */
export const LONGEST_NAME = 255;

/** The characters of `text` as the server counts them: code points, not UTF-16 units. */
export const characters = (text: string): string[] => Array.from(text);

export const ACCEPTED_EXTENSIONS: readonly string[] = ATTACHMENT_TYPES.flatMap((t) => t.extensions);

/** The reasons the server refuses a file, word for word. */
export const NOT_ACCEPTED = `This type of file is not accepted. Accepted: ${ACCEPTED_EXTENSIONS.join(", ")}.`;
export const DOES_NOT_MATCH = "The content of this file does not match its name.";
export const NAME_NOT_VALID = "This file name is not valid.";
export const tooLarge = (megabytes: number, { whenUnpacked = false } = {}) =>
  `This file is too large${whenUnpacked ? " when unpacked" : ""}. The limit is ${megabytes} MB.`;

/** What follows the last dot of the name, lower case; "" when there is no extension. */
export function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : "";
}

/**
 * The name as two attachment names of one page are compared: trimmed and folded to one letter case.
 * The server folds with Python's full Unicode case folding; upper then lower case comes close
 * ("Straße" and "STRASSE" fold alike), and the server stays authoritative.
 */
export function foldedName(name: string): string {
  return name.trim().toUpperCase().toLowerCase();
}

/** The attachment type the name's extension tells, or null if the wiki does not accept it. */
export function attachmentTypeOf(name: string): AttachmentType | null {
  const extension = extensionOf(name);
  return ATTACHMENT_TYPES.find((t) => t.extensions.includes(extension)) ?? null;
}
