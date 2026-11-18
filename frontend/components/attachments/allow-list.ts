/**
 * Which files the upload dialog sends: those whose name's extension tells an
 * accepted attachment type (lib/attachment-types.ts). The file is sent as it
 * is; the server tells its type by the same extension and checks the content.
 */

import { NOT_ACCEPTED, attachmentTypeOf } from "@/lib/attachment-types";

export const MAX_IMAGE_SIZE = 10 * 1024 * 1024;
export const MAX_DOC_SIZE = 50 * 1024 * 1024;

/** The subset of `File` the allow-list needs, so plain objects work in tests. */
export interface FileLike {
  name: string;
  size: number;
}

export type FileCheck = { ok: true; isImage: boolean } | { ok: false; reason: string };

export function checkFile(file: FileLike): FileCheck {
  const kind = attachmentTypeOf(file.name.trim());
  if (!kind) return { ok: false, reason: NOT_ACCEPTED };
  const max = kind.isImage ? MAX_IMAGE_SIZE : MAX_DOC_SIZE;
  if (file.size > max) {
    return {
      ok: false,
      reason: `File too large (${formatSize(file.size)}). Maximum for this type is ${formatSize(max)}.`,
    };
  }
  return { ok: true, isImage: kind.isImage };
}

export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
