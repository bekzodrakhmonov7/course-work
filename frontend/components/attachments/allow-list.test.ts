import { describe, expect, it } from "vitest";
import { MAX_DOC_SIZE, MAX_IMAGE_SIZE, checkFile, formatSize } from "./allow-list";

const file = (name: string, size = 10) => ({ name, size });

const NOT_ACCEPTED =
  "This type of file is not accepted. Accepted: pdf, docx, doc, xlsx, pptx, rtf, md, txt, csv, json, yaml, yml, png, jpg, jpeg, gif, webp.";

describe("checkFile", () => {
  it.each(["pdf", "docx", "doc", "xlsx", "pptx", "rtf", "md", "txt", "csv", "json", "yaml", "yml"])(
    "accepts a .%s file as a document, by its extension alone",
    (extension) => {
      expect(checkFile(file(`Tea.${extension.toUpperCase()}`))).toEqual({ ok: true, isImage: false });
    }
  );

  it.each(["png", "jpg", "jpeg", "gif", "webp"])("accepts a .%s file as an image", (extension) => {
    expect(checkFile(file(`pic.${extension}`))).toEqual({ ok: true, isImage: true });
  });

  it.each(["logo.svg", "page.html", "page.htm", "feed.xml", "archive.zip", "notes", ".txt", "notes."])(
    "refuses %s with the sentence the server says",
    (name) => {
      expect(checkFile(file(name))).toEqual({ ok: false, reason: NOT_ACCEPTED });
    }
  );

  it("rejects an image over the image limit with a readable reason", () => {
    expect(checkFile(file("pic.png", MAX_IMAGE_SIZE)).ok).toBe(true);
    const result = checkFile(file("pic.png", MAX_IMAGE_SIZE + 1));
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.reason).toMatch(/too large.*10\.0 MB/);
  });

  it("applies the larger document limit to documents", () => {
    expect(checkFile(file("big.pdf", MAX_IMAGE_SIZE + 1)).ok).toBe(true);
    expect(checkFile(file("huge.pdf", MAX_DOC_SIZE + 1)).ok).toBe(false);
  });
});

describe("formatSize", () => {
  it("picks a unit by magnitude", () => {
    expect(formatSize(512)).toBe("512 B");
    expect(formatSize(2048)).toBe("2.0 KB");
    expect(formatSize(10 * 1024 * 1024)).toBe("10.0 MB");
  });
});
