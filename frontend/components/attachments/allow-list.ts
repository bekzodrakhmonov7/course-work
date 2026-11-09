/**
 * Which files may become attachments. Mirrors the backend's attachment types in
 * course_work/services/attachments/_types.py; the backend stays authoritative.
 * SVG and HTML are intentionally excluded (script carriers).
 */

export const ALLOWED_IMAGE_TYPES: readonly string[] = [
  "image/png",
  "image/jpeg",
  "image/gif",
  "image/webp",
];

export const ALLOWED_DOC_TYPES: readonly string[] = [
  "text/plain",
  "text/markdown",
  "text/csv",
  "application/json",
  "application/x-yaml",
  "application/pdf",
  "application/msword",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "application/rtf",
];

export const MAX_IMAGE_SIZE = 10 * 1024 * 1024;
export const MAX_DOC_SIZE = 50 * 1024 * 1024;

const ALLOWED_TYPES = new Set([...ALLOWED_IMAGE_TYPES, ...ALLOWED_DOC_TYPES]);

const EXT_TO_TYPE: Record<string, string> = {
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  gif: "image/gif",
  webp: "image/webp",
  txt: "text/plain",
  md: "text/markdown",
  csv: "text/csv",
  json: "application/json",
  yaml: "application/x-yaml",
  yml: "application/x-yaml",
  pdf: "application/pdf",
  doc: "application/msword",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  rtf: "application/rtf",
};

/** The subset of `File` the allow-list needs, so plain objects work in tests. */
export interface FileLike {
  name: string;
  type: string;
  size: number;
}

export function inferContentType(file: Pick<FileLike, "name" | "type">): string {
  if (file.type) return file.type.toLowerCase();
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  return EXT_TO_TYPE[ext] ?? "";
}

export type FileCheck =
  | { ok: true; contentType: string; isImage: boolean }
  | { ok: false; reason: string };

export function checkFile(file: FileLike): FileCheck {
  const contentType = inferContentType(file);
  if (!contentType || !ALLOWED_TYPES.has(contentType)) {
    return {
      ok: false,
      reason:
        "Unsupported file type. Allowed: images (png, jpeg, gif, webp) and common documents (pdf, docx, xlsx, pptx, txt, md, csv, json, yaml, rtf).",
    };
  }
  const isImage = contentType.startsWith("image/");
  const max = isImage ? MAX_IMAGE_SIZE : MAX_DOC_SIZE;
  if (file.size > max) {
    return {
      ok: false,
      reason: `File too large (${formatSize(file.size)}). Maximum for this type is ${formatSize(max)}.`,
    };
  }
  return { ok: true, contentType, isImage };
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
