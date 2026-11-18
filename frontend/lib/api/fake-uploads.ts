/**
 * How the fake API judges an uploaded file, as the server does
 * (course_work/services/attachments): the file name first, then the
 * attachment type its extension tells, then the size against the server's
 * default limit, then the content against that type, then what a Word, Excel
 * or PowerPoint file unpacks to against the server's default limit, by the
 * sizes its archive's central directory declares. The Content-Type the
 * browser gives the file plays no part.
 *
 * The content is judged by the same rules, a little more loosely: a binary
 * type by the first bytes of its signature, Word, Excel and PowerPoint by the
 * folder their archive holds, text as UTF-8 with no NUL byte that, Markdown
 * apart, does not open as markup.
 */

import {
  DOES_NOT_MATCH,
  LONGEST_NAME,
  NAME_NOT_VALID,
  NOT_ACCEPTED,
  characters,
  attachmentTypeOf,
  tooLarge,
  extensionOf,
  type AttachmentType,
} from "../attachment-types";
import { ApiError } from "./errors";

/** The largest attachment, in MB: the server's setting as it starts. */
const LARGEST_ATTACHMENT_MB = 25;
/** The largest a Word, Excel or PowerPoint file may unpack to, in MB: the server's setting as it starts. */
const LARGEST_UNPACKED_MB = 100;
const MB = 1024 * 1024;

const ascii = (text: string) => Array.from(text, (c) => c.charCodeAt(0));

/** The bytes each binary type opens with; null stands for any byte. */
const SIGNATURES: Record<string, (number | null)[]> = {
  "application/pdf": ascii("%PDF-"),
  "application/msword": [0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1],
  "application/rtf": ascii("{\\rtf"),
  "image/png": [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a],
  "image/jpeg": [0xff, 0xd8, 0xff],
  "image/gif": ascii("GIF8"),
  "image/webp": [...ascii("RIFF"), null, null, null, null, ...ascii("WEBP")],
};

/** The folder of the archive that tells Word, Excel and PowerPoint apart. */
const ARCHIVE_FOLDERS: Record<string, string> = {
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "word/",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xl/",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": "ppt/",
};

const MARKUP_OPENINGS = [
  "<!doctype html", "<html", "<head", "<script", "<iframe", "<h1", "<div", "<font",
  "<table", "<a", "<style", "<title", "<b", "<body", "<br", "<p", "<!--", "<svg",
];
const AFTER_A_TAG = [" ", "\t", "\n", "\r", "\f", ">", "/"];

/** The name the file is kept under and its attachment type; throws the server's refusal otherwise. */
export async function judgeUpload(file: File): Promise<{ filename: string; kind: AttachmentType }> {
  const filename = file.name.trim();
  if (
    !extensionOf(filename) ||
    characters(filename).length > LONGEST_NAME ||
    // A path separator or a control character (Unicode's Cc: C0, DEL and C1).
    /[/\\\u0000-\u001f\u007f-\u009f]/.test(filename)
  ) {
    throw new ApiError(NAME_NOT_VALID, 400);
  }
  const kind = attachmentTypeOf(filename);
  if (!kind) throw new ApiError(NOT_ACCEPTED, 415);
  if (file.size > LARGEST_ATTACHMENT_MB * MB) throw new ApiError(tooLarge(LARGEST_ATTACHMENT_MB), 413);
  const bytes = await bytesOf(file);
  if (!holds(kind, bytes)) throw new ApiError(DOES_NOT_MATCH, 415);
  if (ARCHIVE_FOLDERS[kind.contentType] && unpackedSize(bytes) > LARGEST_UNPACKED_MB * MB) {
    throw new ApiError(tooLarge(LARGEST_UNPACKED_MB, { whenUnpacked: true }), 413);
  }
  return { filename, kind };
}

function holds(kind: AttachmentType, bytes: Uint8Array): boolean {
  if (kind.isText) return isText(bytes, kind.mayOpenWithMarkup);
  const folder = ARCHIVE_FOLDERS[kind.contentType];
  if (folder) return opensWith(bytes, ascii("PK\u0003\u0004")) && includes(bytes, ascii(folder));
  return opensWith(bytes, SIGNATURES[kind.contentType]);
}

function isText(bytes: Uint8Array, mayOpenWithMarkup: boolean): boolean {
  if (bytes.includes(0)) return false;
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return false;
  }
  if (mayOpenWithMarkup) return true;
  // TextDecoder drops a leading byte-order mark.
  const start = text.replace(/^[ \t\n\r\f]+/, "").slice(0, 32).toLowerCase();
  if (start.startsWith("<?xml")) return false;
  return !MARKUP_OPENINGS.some((o) => start.startsWith(o) && AFTER_A_TAG.includes(start.charAt(o.length)));
}

/**
 * What the members of a ZIP archive add up to, by the sizes its central directory declares; nothing is
 * unpacked. An archive whose directory cannot be found declares nothing (the server would have refused it
 * as not matching its name; the fake's content check is looser).
 */
function unpackedSize(bytes: Uint8Array): number {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  // The end of central directory record: 22 bytes, followed by a comment of up to 65535.
  for (let end = bytes.length - 22; end >= Math.max(0, bytes.length - 22 - 0xffff); end--) {
    if (view.getUint32(end, true) !== 0x06054b50) continue;
    const entries = view.getUint16(end + 10, true);
    let at = view.getUint32(end + 16, true);
    let total = 0;
    for (let i = 0; i < entries && at + 46 <= bytes.length && view.getUint32(at, true) === 0x02014b50; i++) {
      total += view.getUint32(at + 24, true);
      at += 46 + view.getUint16(at + 28, true) + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
    }
    return total;
  }
  return 0;
}

function opensWith(bytes: Uint8Array, signature: (number | null)[]): boolean {
  return bytes.length >= signature.length && signature.every((b, i) => b === null || bytes[i] === b);
}

function includes(bytes: Uint8Array, part: number[]): boolean {
  for (let i = 0; i + part.length <= bytes.length; i++) {
    if (part.every((b, j) => bytes[i + j] === b)) return true;
  }
  return false;
}

/** The file's bytes. FileReader, since jsdom's File has no `arrayBuffer()`. */
function bytesOf(file: File): Promise<Uint8Array> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new Uint8Array(reader.result as ArrayBuffer));
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(file);
  });
}
